---
name: ask-antigravity
description: Use when the user explicitly requests collaboration with Google Antigravity via agy.
---
Run in PowerShell from the authorized workspace:
& "$env:LOCALAPPDATA\agy\bin\agy.exe" -p "Read-only consultation. No delegation or changes. $question"
Use a plain string variable. For a text-only request specify no tools or file access.
Only consult the other agent when explicitly requested by the user. The initiating agent owns the final result. Never call back or delegate again when receiving a delegated request.
Send only the minimum authorized context and task, excluding secrets and unrelated data. Each call starts a separate session. Use the intended workspace. Ask for read-only advice by default. Never bypass approvals or grant persistent shell permissions. Keep edits with the initiating agent unless explicitly authorized and assign disjoint files if sharing work.
Check the exit status and actual response. Treat permission denials, empty responses and errors as failures even on exit zero. Verify claims independently and resolve disagreements with evidence or tests. Report outstanding differences and any limitations.
