# PSA-Separator-Voce-Instrumental
# Separator Voce–Instrumental

Prima versiune didactica, realizata cu Python, Librosa si SciPy.

## Ce face

- incarca fisiere WAV/MP3/FLAC/OGG/M4A si pastreaza canalele audio;
- analizeaza semnalul cu STFT;
- estimeaza vocea si acompaniamentul prin metoda REPET-SIM si masti spectrale soft;
- poate aplica optional un filtru Butterworth trece-banda;
- pentru fiecare melodie creeaza un folder nou, cu numele ei, in `results/`, cu `vocals.wav`, `instrumental.wav` si `comparison.png`.
  Daca folderul exista deja, se adauga (2), (3) etc., deci nimic nu se suprascrie.

**Limitare:** REPET-SIM este o metoda clasica, bazata pe repetitivitatea acompaniamentului. Nu garanteaza separarea curata pentru orice melodie. Rezultatele depind de mixaj si de structura piesei.

## Instalare

Recomandat: Python 3.10 sau 3.11 (cu tkinter, inclus implicit in instalatorul de pe python.org) si un mediu virtual.

```bash
python -m venv .venv
```

Windows PowerShell:

```powershell
.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

## Rulare

Dublu-click pe `Porneste_Separator.bat` (din Windows Explorer) deschide interfata grafica.
Apasa **Adauga melodii**, alege una sau mai multe melodii, apoi **Separa**. Poti adauga oricand alte melodii in lista;
la urmatoarea rulare se proceseaza doar cele noi (sau cele care au dat eroare).

Din linia de comanda:

```bash
python main.py "cale/catre/melodie.mp3"
python main.py "cale/catre/melodie.wav" --bandpass 80 10000
python main.py "cale/catre/melodie.wav" --no-plot
```

Daca interfata nu porneste, ruleaza `.venv\Scripts\python.exe gui.py` intr-un terminal ca sa vezi eroarea
(sau citeste `gui_error.log`).

## Structura

- `gui.py` – interfata grafica (tkinter);
- `main.py` – incarcare, separare, filtrare, export si vizualizare;
- `Porneste_Separator.bat` – lansator pentru interfata, fara fereastra cmd;
- `requirements.txt` – bibliotecile necesare;
- `results/<nume melodie>/` – fisiere generate la rulare.
