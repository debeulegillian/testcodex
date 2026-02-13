# Local Calorie Tracker (ChatGPT-powered)

A local Linux web app that lets you write what you ate in plain language and uses ChatGPT to estimate calories and macros.

## Features
- Free-text meal input
- OpenAI API call for calorie + macro estimation
- Daily totals and per-entry history
- Local SQLite storage in `calories.db`

## Setup
1. Set your API key:
   ```bash
   export OPENAI_API_KEY="your_key_here"
   ```
2. (Optional) choose model:
   ```bash
   export OPENAI_MODEL="gpt-4o-mini"
   ```

## Run
```bash
python app.py
```
Open `http://localhost:8000`.

## Notes
- Data is stored locally in SQLite.
- Macro values are estimates, not medical advice.
