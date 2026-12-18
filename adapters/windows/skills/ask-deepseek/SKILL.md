---
name: ask-deepseek
description: Use when the user explicitly asks to consult DeepSeek via CLI for a second opinion or collaboration.
---
Run from PowerShell with $question set to a plain string containing only the authorized question and essential context. Set $peer = 'DeepSeek'. Never interpolate untrusted data into executable code.

    & "$HOME\.cache\codex-runtimes\codex-primary-runtime\dependencies\native\powershell\pwsh.exe" -NoProfile -File "$HOME\.dsh\peer-cli\Ask-Peer.ps1" -Peer $peer -Question $question

Each consultation starts a separate session in an empty working directory. Do not forward secrets, unrelated data or files. Never delegate an incoming peer request. Keep changes with the initiating agent. Respect approvals. Report blocked or empty results honestly, verify the reply and resolve disagreements with evidence.
