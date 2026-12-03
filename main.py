"""Separator Voce-Instrumental - prima versiune didactica.

Metoda principala: REPET-SIM + soft masks pe spectrograma STFT.
Aceasta metoda este o aproximare clasica si nu garanteaza separarea perfecta.
"""

from __future__ import annotations

import argparse
import re
from pathlib import Path

import librosa
import librosa.display
import matplotlib

matplotlib.use("Agg")  # fara fereastra; sigur de folosit din thread-uri
import matplotlib.pyplot as plt
import numpy as np
import soundfile as sf
from scipy.signal import butter, sosfiltfilt


def load_audio(file_path: Path) -> tuple[np.ndarray, int]:
    """Incarca audio fara resampling si pastreaza canalele stereo.

    Returneaza un array cu forma (canale, esantioane).
    """
    if not file_path.exists():
        raise FileNotFoundError(f"Fisierul nu exista: {file_path}")

    audio, sample_rate = librosa.load(
        str(file_path),
        sr=None,       # pastram sample rate-ul original
        mono=False,    # nu combinam canalele stereo
    )

    if audio.ndim == 1:
        audio = audio[np.newaxis, :]

    if audio.ndim != 2 or audio.shape[1] == 0:
        raise ValueError("Fisierul audio nu contine date audio valide.")

    return audio.astype(np.float32), int(sample_rate)


def separate_channel_repet_sim(
    signal: np.ndarray,
    sample_rate: int,
    n_fft: int = 2048,
    hop_length: int = 512,
    background_margin: float = 2.0,
    foreground_margin: float = 10.0,
) -> tuple[np.ndarray, np.ndarray]:
    """Estimeaza prim-planul (voce) si acompaniamentul pentru un canal.

    REPET-SIM cauta tipare spectrale repetitive in timp. In multe melodii,
    acompaniamentul este mai repetitiv decat linia vocala, dar presupunerea
    nu este valabila pentru orice piesa.
    """
    if signal.size < n_fft:
        raise ValueError(
            f"Audio prea scurt pentru analiza STFT: sunt necesare cel putin {n_fft} esantioane."
        )

    # STFT: semnalul este reprezentat in timp-frecventa.
    stft_matrix = librosa.stft(
        signal,
        n_fft=n_fft,
        hop_length=hop_length,
    )

    magnitude, phase = librosa.magphase(stft_matrix)

    # Latimea cautarii este exprimata in cadre; evitam o valoare prea mare
    # pentru clipurile foarte scurte.
    requested_width = int(
        librosa.time_to_frames(2.0, sr=sample_rate, hop_length=hop_length)
    )
    width = max(1, min(requested_width, magnitude.shape[1] - 1))

    # Estimarea spectrului de fond pe baza cadrelor similare.
    background_estimate = librosa.decompose.nn_filter(
        magnitude,
        aggregate=np.median,
        metric="cosine",
        width=width,
    )
    background_estimate = np.minimum(magnitude, background_estimate)

    # Masti spectrale soft: reduc tranzitiile bruste si artefactele.
    foreground_mask = librosa.util.softmask(
        magnitude - background_estimate,
        foreground_margin * background_estimate,
        power=2,
    )
    background_mask = librosa.util.softmask(
        background_estimate,
        background_margin * (magnitude - background_estimate),
        power=2,
    )

    foreground_spectrum = foreground_mask * magnitude
    background_spectrum = background_mask * magnitude

    # Reconstruim semnalele folosind faza originala si ISTFT.
    estimated_vocals = librosa.istft(
        foreground_spectrum * phase,
        hop_length=hop_length,
        length=len(signal),
    )
    estimated_instrumental = librosa.istft(
        background_spectrum * phase,
        hop_length=hop_length,
        length=len(signal),
    )

    return estimated_vocals.astype(np.float32), estimated_instrumental.astype(np.float32)


def apply_bandpass(
    audio: np.ndarray,
    sample_rate: int,
    low_hz: float,
    high_hz: float,
    order: int = 4,
) -> np.ndarray:
    """Aplica un filtru Butterworth trece-banda pe axa esantioanelor."""
    nyquist = sample_rate / 2.0
    if not (0 < low_hz < high_hz < nyquist):
        raise ValueError(
            f"Banda trebuie sa respecte 0 < LOW < HIGH < {nyquist:.1f} Hz (Nyquist)."
        )

    sos = butter(
        order,
        [low_hz, high_hz],
        btype="bandpass",
        fs=sample_rate,
        output="sos",
    )
    return sosfiltfilt(sos, audio, axis=-1).astype(np.float32)


def save_audio(file_path: Path, audio: np.ndarray, sample_rate: int) -> None:
    """Salveaza canalele in format WAV PCM 16-bit."""
    file_path.parent.mkdir(parents=True, exist_ok=True)
    audio_for_file = audio.T if audio.shape[0] > 1 else audio[0]
    sf.write(file_path, audio_for_file, sample_rate, subtype="PCM_16")


def plot_results(
    original: np.ndarray,
    vocals: np.ndarray,
    instrumental: np.ndarray,
    sample_rate: int,
    output_path: Path,
    hop_length: int = 512,
) -> None:
    """Salveaza formele de unda si spectrogramele celor trei semnale."""
    signals = [original, vocals, instrumental]
    titles = ["Original", "Voce estimata", "Instrumental estimat"]

    fig, axes = plt.subplots(3, 2, figsize=(14, 10))

    for row, (audio, title) in enumerate(zip(signals, titles)):
        mono = librosa.to_mono(audio) if audio.shape[0] > 1 else audio[0]
        librosa.display.waveshow(mono, sr=sample_rate, ax=axes[row, 0])
        axes[row, 0].set_title(f"{title} - forma de unda")
        axes[row, 0].set_xlabel("Timp (s)")
        axes[row, 0].set_ylabel("Amplitudine")

        spectrum = np.abs(librosa.stft(mono, hop_length=hop_length))
        db_spectrum = librosa.amplitude_to_db(spectrum, ref=np.max)
        image = librosa.display.specshow(
            db_spectrum,
            sr=sample_rate,
            hop_length=hop_length,
            x_axis="time",
            y_axis="log",
            ax=axes[row, 1],
        )
        axes[row, 1].set_title(f"{title} - spectrograma")
        fig.colorbar(image, ax=axes[row, 1], format="%+2.0f dB")

    fig.tight_layout()
    output_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(output_path, dpi=150)
    plt.close(fig)


def make_run_dir(base_dir: Path, input_path: Path) -> Path:
    """Creeaza un folder nou, cu numele melodiei, in folderul de baza.

    Daca exista deja un folder cu acelasi nume, adauga (2), (3) etc.,
    ca rezultatele vechi sa nu fie suprascrise.
    """
    name = re.sub(r'[<>:"/\\|?*]', "_", input_path.stem).strip(" .") or "melodie"
    candidate = base_dir / name
    counter = 2
    while candidate.exists():
        candidate = base_dir / f"{name} ({counter})"
        counter += 1
    candidate.mkdir(parents=True)
    return candidate


def process_file(
    input_path: Path,
    output_dir: Path,
    bandpass: tuple[float, float] | None = None,
    make_plot: bool = True,
    log=print,
    progress=None,
) -> Path:
    """Separa melodia si salveaza rezultatele in output_dir/<nume melodie>/.

    log(text) primeste mesajele de stare; progress(0..1) primeste progresul.
    Returneaza folderul in care au fost salvate fisierele.
    """

    def step(fraction: float) -> None:
        if progress is not None:
            progress(fraction)

    step(0.02)
    audio, sample_rate = load_audio(input_path)
    channel_count, sample_count = audio.shape
    duration = sample_count / sample_rate

    log(f"Fisier: {input_path.name}")
    log(f"Canale: {channel_count}")
    log(f"Sample rate: {sample_rate} Hz")
    log(f"Durata: {duration:.2f} secunde")
    log("Separare in curs... (poate dura cateva minute pentru melodii lungi)")

    vocal_channels = []
    instrumental_channels = []
    for channel_index, channel in enumerate(audio):
        step(0.08 + 0.72 * channel_index / channel_count)
        log(f"  Procesez canalul {channel_index + 1}/{channel_count}...")
        vocal, instrumental = separate_channel_repet_sim(channel, sample_rate)
        vocal_channels.append(vocal)
        instrumental_channels.append(instrumental)

    vocals = np.stack(vocal_channels, axis=0)
    instrumental = np.stack(instrumental_channels, axis=0)

    # Filtrul optional este un pas de conditionare/equalizare, nu mecanismul
    # principal care identifica vocea.
    if bandpass is not None:
        low_hz, high_hz = bandpass
        vocals = apply_bandpass(vocals, sample_rate, low_hz, high_hz)
        instrumental = apply_bandpass(instrumental, sample_rate, low_hz, high_hz)

    # Folderul se creeaza abia acum, ca o rulare esuata sa nu lase foldere goale.
    run_dir = make_run_dir(output_dir, input_path)
    step(0.84)
    log("Salvez fisierele audio...")
    save_audio(run_dir / "vocals.wav", vocals, sample_rate)
    save_audio(run_dir / "instrumental.wav", instrumental, sample_rate)

    if make_plot:
        step(0.90)
        log("Generez graficele...")
        plot_results(audio, vocals, instrumental, sample_rate, run_dir / "comparison.png")

    step(1.0)
    log("Gata! Fisiere generate:")
    log(f"  Folder:      {run_dir}")
    log(f"  Voce:        {run_dir / 'vocals.wav'}")
    log(f"  Instrumental:{run_dir / 'instrumental.wav'}")
    if make_plot:
        log(f"  Grafice:     {run_dir / 'comparison.png'}")
    return run_dir


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Separare didactica voce/instrumental folosind Librosa si SciPy."
    )
    parser.add_argument("input_file", type=Path, help="Fisier WAV/MP3 de intrare")
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=Path("results"),
        help="Folderul de baza; pentru fiecare melodie se creeaza un subfolder cu numele ei (implicit: results)",
    )
    parser.add_argument(
        "--bandpass",
        nargs=2,
        type=float,
        metavar=("LOW_HZ", "HIGH_HZ"),
        help="Filtru Butterworth optional, de exemplu: --bandpass 80 12000",
    )
    parser.add_argument(
        "--no-plot",
        action="store_true",
        help="Nu genera imaginea cu formele de unda si spectrogramele",
    )
    args = parser.parse_args()

    try:
        process_file(
            args.input_file,
            args.output_dir,
            bandpass=tuple(args.bandpass) if args.bandpass else None,
            make_plot=not args.no_plot,
        )
    except (FileNotFoundError, ValueError, RuntimeError) as error:
        parser.exit(1, f"Eroare: {error}\n")


if __name__ == "__main__":
    main()