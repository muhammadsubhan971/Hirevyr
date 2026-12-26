# HireVyr

Final year project: a hiring assessment platform. Candidates fix code with an
AI assistant that plants known faults; we measure whether they catch them.
Current scope: coding pillar only.

## Environment
- Windows, Docker Desktop, Python 3.12
- Sandbox image: hirevyr-sandbox (see sandbox/Dockerfile)

## Rules
- Build only the step asked. Do not start later steps.
- Show a short plan before writing code.
- Code comments in English, short and simple.
- Do not edit tasks/ or sandbox/ unless asked.
- No new dependencies without asking.
- Never claim something works without running it. Show the real output.

## Token rules
- Read only the files named in the task.
- Edit in place; do not reprint whole files.
- Plan: max 5 bullets. No long explanations.
- Report only changed files and the test summary line (show errors if any fail).

Temp-folder PermissionError is a known sandbox issue: don't try to fix it;
report it and let the user run pytest locally.