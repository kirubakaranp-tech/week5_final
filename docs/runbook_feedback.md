# Runbook peer test

Peer: ________________   Date: ____________

The peer followed `docs/runbook.md` alone, without my help. I only watched and wrote down where
they got stuck.

| Step | Where they got stuck | How long | What I changed in the runbook |
|---|---|---|---|
|  |  |  |  |
|  |  |  |  |
|  |  |  |  |

Result: live URL reached? ____   `/health` ok? ____   5 smoke questions ok? ____

## Problems I hit myself during the first deploy (already fixed in the runbook)

| Step | Problem | Fix added to the runbook |
|---|---|---|
| 4 | "My IP" picked my IPv6 address, so ssh timed out | Type the IPv4 address from checkip.amazonaws.com by hand |
| 4 | t3.micro is too small for the AI models | Use t3.small and add 4 GB swap |
| 6 | `ssh` refused the key: "bad permissions" | Second `icacls` command removes the other users |
| 6 | I typed the `.env` lines into the terminal | Note that they go into the file with nano |
| 8 | Ran `curl localhost` on my PC instead of the server | Note on what `localhost` means |
| 8 | Browser timed out: port 8000 rule was missing | Both rules listed in a table in step 4 |
