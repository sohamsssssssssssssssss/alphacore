# Archive

Side projects moved out of the way of the three core parts (research discipline, the C++ engine,
model checking). Nothing was deleted, and none of this is maintained. [INVENTORY.md](INVENTORY.md)
lists every module, what uses it, and why some side parts could not move.

The last commit where these ran in their old places is `d85a8eb`.

| path | what it was | status |
|---|---|---|
| `frontend/` | React/Vite dashboard | CI still builds it. The build passing says nothing about whether the screens match the backend. |
| `docs/` | Docusaurus site, and `verdict.md`, an earlier moving-average study | Not built or deployed by CI. The text is old and has not been checked against the code. `verdict.md` found no edge after costs. |
| `monitoring/` | Prometheus and Grafana config | Still mounted by `docker-compose.yml`. Not exercised by any test. |
| `health_check/` | Component health checker with Slack alerts | No code imported it apart from its test. Its test is no longer collected by CI. |
| `rl/` | PPO agent and its trading environment | Single-agent, synthetic data only, one smoke test. It does not import from here (`engines` resolves to `backend/engines`); check out `d85a8eb` to run it. |

Still in `backend/` because the API, the paper runner or a registered research script imports them:
the LSTM and ML engine, the spoof and iceberg detectors (exercised on synthetic data only), the HMM
regime detector and the NSGA-II optimizer.
