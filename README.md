# Lumina Smart Bookstore — Group H

## Setup (Windows PowerShell)
```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python setup_catalog.py
```
On macOS use `python3 -m venv .venv` and `source .venv/bin/activate`; ensure Tkinter and camera permissions are available.

Copy the two model files described in `models/README.md` from the working installation. Install Ollama separately, start it and run `ollama pull llama3.2:1b`.

```sh
python app.py --create-admin
python app.py
```
Create a new local administrator with your own face. The package starts with a fresh demo catalog, not existing customer data. Run tests with `python -m unittest discover -s tests -v`. Older tests are retained and may need updates.

Do not commit customer databases, face profiles, private data or virtual environments. Review image redistribution rights before public upload.

## Modular architecture and ownership
`app.py` combines seven mixin classes into one Tkinter application. Run the same entry point as before; individual modules are not standalone programs.

| Owner | Files |
|---|---|
| Md Yeasin Arafat — Authentication | authentication.py, face_auth.py |
| Yeasin Arafat Riyad | catalog.py, image_search.py, reading_journey.py |
| Andony Ariza — Chatbot | chatbot.py, chatbot_ui.py, public/ |
| Juan Samuel Genao Marte — Transactions | transactions.py |
| Sheikh Tanvir Hossain — Administration and reviews | administration.py, reviews.py |
| Shared | app.py, ui_common.py, database.py, requirements.txt |

The database API, schema and business logic remain in database.py for compatibility. Coordinate edits to that file. The 60 original GUI methods were moved without changing their syntax trees. The original chatbot, database and biometric implementations are unchanged. The original and modular versions both pass 52 of 56 existing tests; the same four chatbot tests fail. GUI smoke tests were run with a virtual display; live camera and Ollama verification remain pending.

Use the modular version as a shared baseline, then create individual branches and merge genuine changes through pull requests. Do not overwrite the original working folder until local testing succeeds.
