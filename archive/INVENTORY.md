# Module inventory

Taken at `origin/main` d85a8eb, before anything moved.

## How to read it

- Python rows come from an AST import graph over every tracked `.py` file, including imports inside
  functions and the bare imports that rely on `sys.path` edits (`backend/sandbox`).
- `fwd`, `pit`, `engine`, `report`, `main` mean: in the transitive import closure of
  `momentum_forward.py`, of `experiments/pit/`, of `engine/` plus `backend/tests/cpp/`, of
  `scripts/report/`, and of `backend/main.py` (the CI "Check imports" step and the backend image).
- `CI tests` means some test file collected by CI reaches the module.
- "direct test files" are the test files that import it by name.
- Also checked by grep: `importlib` / `__import__` / `subprocess` calls, `ci.yml`, compose,
  Dockerfiles, `Makefile`, `RUN.sh`, `SETUP.sh`, `backend/pytest.ini`, `scripts/reproduce.py`,
  `report/SOURCES.md` inputs and the paths cited in `research/REGISTRY.md`. The one dynamic import
  (`backend/data/nse_fetcher.py`) loads a third-party broker class, not a repo module.

## Everything that is not a Python import graph

| path | used by | needed by | decision |
|---|---|---|---|
| `frontend/` (React dashboard) | compose `frontend`; CI `frontend` and `docker` jobs | CI build only; no core code | move to `archive/frontend/`, repoint CI and compose |
| `monitoring/` (Prometheus, Grafana config) | compose `prometheus`, `grafana` | nothing in CI or core | move to `archive/monitoring/`, repoint compose |
| `docs/` (Docusaurus site, `verdict.md`) | nothing (no workflow builds or deploys it) | nothing | move to `archive/docs/` |
| `engine/` (incl. `engine/legacy/`) | CI `cpp`, `backend`; `scripts/reproduce.py`; report figures and benchmarks | core | stays |
| `specs/` | CI `tla`; report tables | core | stays |
| `research/` (incl. `research/archive/`) | registry, protocols, report inputs, forward log | core | stays |
| `data_snapshots/` | experiments, forward test, PIT, report | core | stays |
| `report/`, `scripts/` | CI `report-assets`, `backend` | core | stays |
| `benchmarks/` | `run_n10.sh` runs the engine's `add_bench`; `run_benchmark.py` and `results.md` are an old HTTP load test | `run_n10.sh` is engine tooling | stays |
| `ALPHACORE_STATUS_REPORT.md` | report input; README | report | stays |
| `PAPER_TRADING_LOG.md` | README evidence link | research record | stays |
| `backend/c_ext/*.c` | built by `c_ext/build.py`, in `main`'s closure | main | stays |
| `backend/paper_trading/*.json`, `.env.example` | paper-trading harness | CI tests | stays |
| `backend/real_data_results.json` | written by a research script | research record | stays |

## Listed side parts that could not move

| side part | what pins it |
|---|---|
| LSTM, ML engine | `main` -> `api/ml.py` -> `engines/ml/ml_engine.py` -> `lstm_model.py` |
| spoof and iceberg detectors | `main` -> `api/detections.py`, `data/orderbook_state.py` |
| HMM regime detector | `paper_runner.py` imports it (CI: `test_paper_runner.py`); `engines/marl/__init__.py` loads it |
| NSGA-II | `experiments/run_real_backtest.py` imports it, and that script is the protocol cited by registry #1 |
| `backend/metrics.py` | imported by the scheduler and both detectors |

Moved from the RL package: `ppo_agent.py` and `trading_env.py`. Only `engines/marl/__init__.py` and
their one test imported them.

Modules with no importer and no test (`data/angel_feed.py`, `models/database.py`,
`benchmarks/bench_c_ext.py`, several one-off experiment scripts) stay: they are not in the list of
side parts, and some are cited by research reports.

## Python modules

| module | imported by (non-test) | direct test files | needed by | decision |
|---|---|---|---|---|
| `backend/api/__init__.py` | api/alpha.py, api/detections.py, api/signals.py, main.py | test_ha.py | main, CI tests | stays |
| `backend/api/alpha.py` | main.py | - | main, CI tests | stays |
| `backend/api/backtest.py` | main.py | - | main, CI tests | stays |
| `backend/api/detections.py` | main.py | - | main, CI tests | stays |
| `backend/api/fix_api.py` | main.py | - | main, CI tests | stays |
| `backend/api/flow.py` | main.py | - | main, CI tests | stays |
| `backend/api/ha.py` | main.py | test_ha.py | main, CI tests | stays |
| `backend/api/health.py` | main.py | test_ha.py | main, CI tests | stays |
| `backend/api/heatmap.py` | main.py | - | main, CI tests | stays |
| `backend/api/microstructure.py` | main.py | - | main, CI tests | stays |
| `backend/api/ml.py` | main.py | - | main, CI tests | stays |
| `backend/api/narrative.py` | main.py | - | main, CI tests | stays |
| `backend/api/orderbook.py` | main.py | - | main, CI tests | stays |
| `backend/api/rate_limit.py` | api/alpha.py, api/detections.py, api/signals.py, main.py | - | main, CI tests | stays |
| `backend/api/regulatory.py` | main.py | - | main, CI tests | stays |
| `backend/api/signals.py` | main.py | - | main, CI tests | stays |
| `backend/api/websocket.py` | main.py | - | main, CI tests | stays |
| `backend/audit/__init__.py` | paper_digest.py, paper_runner.py | test_audit_logger.py, test_cpp_python_integration.py | engine, CI tests | stays |
| `backend/audit/audit_logger.py` | paper_digest.py, paper_runner.py | test_audit_logger.py, test_cpp_python_integration.py | engine, CI tests | stays |
| `backend/backtest/__init__.py` | backtest/report_generator.py, backtest/walk_forward.py | test_walk_forward.py | CI tests | stays |
| `backend/backtest/report_generator.py` | backtest/walk_forward.py | - | CI tests | stays |
| `backend/backtest/walk_forward.py` | backtest/report_generator.py | test_walk_forward.py | CI tests | stays |
| `backend/benchmarks/bench_c_ext.py` | - | - | - | stays |
| `backend/c_ext/__init__.py` | benchmarks/bench_c_ext.py, data/orderbook_state.py | test_c_ext.py | main, CI tests | stays |
| `backend/c_ext/build.py` | c_ext/__init__.py | - | main, CI tests | stays |
| `backend/config.py` | data/scheduler.py, database.py, main.py | - | main, CI tests | stays |
| `backend/data/__init__.py` | api/microstructure.py, data/nse_pipeline.py, data/scheduler.py, engines/alpha_engine.py, experiments/fetch_nifty50_data.py, main.py, paper_runner.py, scripts/freeze_data.py | test_e2e_smoke.py, test_nse_fetcher.py, test_nse_pipeline.py, test_scheduler.py, test_yfinance_feed.py | main, CI tests | stays |
| `backend/data/angel_feed.py` | - | - | - | stays |
| `backend/data/db_models.py` | data/nse_pipeline.py | - | CI tests | stays |
| `backend/data/nifty50_symbols.py` | experiments/fetch_nifty50_data.py, scripts/freeze_data.py | - | - | stays |
| `backend/data/nse_fetcher.py` | data/scheduler.py, main.py | test_nse_fetcher.py | main, CI tests | stays |
| `backend/data/nse_pipeline.py` | - | test_e2e_smoke.py, test_nse_pipeline.py | CI tests | stays |
| `backend/data/orderbook_state.py` | data/scheduler.py, main.py | - | main, CI tests | stays |
| `backend/data/scheduler.py` | api/microstructure.py, engines/alpha_engine.py, main.py | test_scheduler.py | main, CI tests | stays |
| `backend/data/yfinance_feed.py` | paper_runner.py | test_yfinance_feed.py | CI tests | stays |
| `backend/database.py` | api/detections.py, api/ha.py, api/health.py, api/heatmap.py, api/narrative.py, api/signals.py, api/websocket.py, data/orderbook_state.py, data/scheduler.py, engines/alpha_engine.py, main.py, models/database.py | test_ha.py | main, CI tests | stays |
| `backend/engines/__init__.py` | api/alpha.py, api/backtest.py, api/detections.py, api/fix_api.py, api/flow.py, api/health.py, api/microstructure.py, api/ml.py, api/regulatory.py, backtest/walk_forward.py, data/nse_pipeline.py, data/orderbook_state.py, data/scheduler.py, engines/alpha_engine.py, engines/backtester.py, engines/fix_session.py, engines/marl/__init__.py, engines/marl/ppo_agent.py, engines/marl/trading_env.py, engines/ml/backtest_ml.py, engines/ml/features.py, engines/ml/ml_engine.py, engines/ml/trainer.py, engines/signals/__init__.py, experiments/basket_backtest.py, experiments/cross_sectional_diagnostic.py, experiments/cross_sectional_experiment.py, experiments/diagnostic_weight_check.py, experiments/erratum_1_rerun.py, experiments/intraday_signal_experiment.py, experiments/k12_restated.py, experiments/k_expansion_experiment.py, experiments/momentum_forward.py, experiments/momentum_runner.py, experiments/monthly_rebalance_test.py, experiments/oos_basket.py, experiments/overnight_gap_experiment.py, experiments/pit/report.py, experiments/pit/simulator.py, experiments/real_data_validation.py, experiments/run_real_backtest.py, experiments/run_real_data_experiment.py, experiments/universe_expansion_experiment.py, experiments/weight_comparison.py, paper_runner.py, paper_trading/costs.py, sandbox/regime_diagnostic.py, scripts/rerun_v2.py | test_alpha.py, test_alpha_engine.py, test_backtest.py, test_backtest_metrics.py, test_cost_model.py, test_costs.py, test_cpp_python_integration.py, test_e2e_smoke.py, test_factor_residualizer.py, test_features.py, test_fix.py, test_flow_analyzer.py, test_heatmap_engine.py, test_hmm_regime.py, test_iceberg_detector.py, test_microstructure.py, test_ml.py, test_momentum_12_1.py, test_momentum_forward.py, test_momentum_inputs.py, test_multi_model.py, test_nse_pipeline.py, test_nsga2.py, test_ppo_agent.py, test_properties.py, test_purged_kfold.py, test_regulatory.py, test_runner.py, test_sharpe_consistency.py, test_signals.py, test_simulate_rebalanced.py, test_spoof_detector.py, test_walk_forward.py | fwd, pit, engine, main, CI tests | stays |
| `backend/engines/alpha_engine.py` | api/alpha.py, data/scheduler.py | test_alpha.py, test_alpha_engine.py, test_properties.py | main, CI tests | stays |
| `backend/engines/backtest_metrics.py` | backtest/walk_forward.py, engines/backtester.py, experiments/basket_backtest.py, experiments/cross_sectional_diagnostic.py, experiments/cross_sectional_experiment.py, experiments/intraday_signal_experiment.py, experiments/k12_restated.py, experiments/k_expansion_experiment.py, experiments/momentum_runner.py, experiments/monthly_rebalance_test.py, experiments/oos_basket.py, experiments/overnight_gap_experiment.py, experiments/pit/report.py, experiments/real_data_validation.py, experiments/run_real_backtest.py, experiments/run_real_data_experiment.py, experiments/universe_expansion_experiment.py, experiments/weight_comparison.py, sandbox/regime_diagnostic.py, scripts/rerun_v2.py | test_backtest.py, test_backtest_metrics.py, test_properties.py, test_runner.py, test_sharpe_consistency.py, test_walk_forward.py | fwd, pit, engine, main, CI tests | stays |
| `backend/engines/backtester.py` | api/backtest.py, api/ml.py, engines/ml/backtest_ml.py, engines/ml/features.py, engines/ml/ml_engine.py, engines/ml/trainer.py, experiments/diagnostic_weight_check.py, experiments/real_data_validation.py, experiments/run_real_backtest.py, experiments/run_real_data_experiment.py, experiments/weight_comparison.py | test_backtest.py, test_ml.py, test_properties.py | engine, main, CI tests | stays |
| `backend/engines/circuit_breaker.py` | api/health.py, api/regulatory.py, data/scheduler.py | test_properties.py, test_regulatory.py | main, CI tests | stays |
| `backend/engines/cost_model.py` | backtest/walk_forward.py, engines/backtester.py, engines/marl/ppo_agent.py, engines/marl/trading_env.py, engines/ml/ml_engine.py, experiments/basket_backtest.py, experiments/cross_sectional_diagnostic.py, experiments/cross_sectional_experiment.py, experiments/erratum_1_rerun.py, experiments/intraday_signal_experiment.py, experiments/k12_restated.py, experiments/k_expansion_experiment.py, experiments/momentum_forward.py, experiments/momentum_runner.py, experiments/oos_basket.py, experiments/overnight_gap_experiment.py, experiments/pit/simulator.py, experiments/real_data_validation.py, experiments/run_real_backtest.py, experiments/run_real_data_experiment.py, experiments/universe_expansion_experiment.py, experiments/weight_comparison.py, paper_runner.py, paper_trading/costs.py | test_cost_model.py, test_costs.py, test_cpp_python_integration.py, test_e2e_smoke.py, test_momentum_12_1.py, test_momentum_forward.py, test_momentum_inputs.py, test_multi_model.py, test_ppo_agent.py, test_simulate_rebalanced.py, test_walk_forward.py | fwd, pit, engine, main, CI tests | stays |
| `backend/engines/factor_residualizer.py` | backtest/walk_forward.py | test_factor_residualizer.py | CI tests | stays |
| `backend/engines/fix_parser.py` | api/fix_api.py, engines/fix_session.py | test_fix.py | main, CI tests | stays |
| `backend/engines/fix_session.py` | api/fix_api.py | test_fix.py | main, CI tests | stays |
| `backend/engines/flow_engine.py` | api/detections.py, api/flow.py, data/orderbook_state.py | test_flow_analyzer.py, test_properties.py | main, CI tests | stays |
| `backend/engines/heatmap_engine.py` | data/orderbook_state.py | test_heatmap_engine.py | main, CI tests | stays |
| `backend/engines/iceberg_detector.py` | api/detections.py, data/orderbook_state.py | test_iceberg_detector.py | main, CI tests | stays |
| `backend/engines/kill_switch.py` | api/health.py, api/regulatory.py, data/scheduler.py | test_regulatory.py | main, CI tests | stays |
| `backend/engines/liquidity_score.py` | data/scheduler.py | test_microstructure.py | main, CI tests | stays |
| `backend/engines/market_impact.py` | api/microstructure.py | test_microstructure.py | main, CI tests | stays |
| `backend/engines/marl/__init__.py` | engines/marl/ppo_agent.py, engines/marl/trading_env.py, experiments/run_real_backtest.py, experiments/run_real_data_experiment.py, paper_runner.py | test_hmm_regime.py, test_nsga2.py, test_ppo_agent.py | CI tests | stays |
| `backend/engines/marl/hmm_regime.py` | engines/marl/__init__.py, engines/marl/ppo_agent.py, engines/marl/trading_env.py, paper_runner.py | test_hmm_regime.py, test_ppo_agent.py | CI tests | stays |
| `backend/engines/marl/nsga2_optimizer.py` | experiments/run_real_backtest.py, experiments/run_real_data_experiment.py | test_nsga2.py | CI tests | stays |
| `backend/engines/marl/ppo_agent.py` | engines/marl/__init__.py | test_ppo_agent.py | CI tests | move to archive/rl/ |
| `backend/engines/marl/trading_env.py` | engines/marl/__init__.py, engines/marl/ppo_agent.py | - | CI tests | move to archive/rl/ |
| `backend/engines/ml/__init__.py` | api/ml.py, backtest/walk_forward.py, data/nse_pipeline.py, engines/ml/backtest_ml.py, engines/ml/ml_engine.py, engines/ml/trainer.py, paper_runner.py | test_cpp_python_integration.py, test_e2e_smoke.py, test_features.py, test_ml.py, test_multi_model.py, test_nse_pipeline.py, test_walk_forward.py | engine, main, CI tests | stays |
| `backend/engines/ml/backtest_ml.py` | api/ml.py | test_ml.py | main, CI tests | stays |
| `backend/engines/ml/features.py` | backtest/walk_forward.py, data/nse_pipeline.py, engines/ml/ml_engine.py, engines/ml/trainer.py, paper_runner.py | test_cpp_python_integration.py, test_e2e_smoke.py, test_features.py, test_ml.py, test_multi_model.py, test_nse_pipeline.py, test_walk_forward.py | engine, main, CI tests | stays |
| `backend/engines/ml/lstm_model.py` | engines/ml/ml_engine.py | - | engine, main, CI tests | stays |
| `backend/engines/ml/ml_engine.py` | api/ml.py, paper_runner.py | test_cpp_python_integration.py, test_e2e_smoke.py, test_ml.py, test_multi_model.py | engine, main, CI tests | stays |
| `backend/engines/ml/trainer.py` | engines/ml/backtest_ml.py, engines/ml/ml_engine.py | test_ml.py | engine, main, CI tests | stays |
| `backend/engines/otr_monitor.py` | api/regulatory.py, data/scheduler.py | test_regulatory.py | main, CI tests | stays |
| `backend/engines/purged_kfold.py` | engines/ml/ml_engine.py, paper_runner.py | test_cpp_python_integration.py, test_e2e_smoke.py, test_multi_model.py, test_purged_kfold.py | engine, main, CI tests | stays |
| `backend/engines/risk_limits.py` | api/regulatory.py, engines/alpha_engine.py | test_properties.py, test_regulatory.py | main, CI tests | stays |
| `backend/engines/signals/__init__.py` | engines/alpha_engine.py | test_alpha.py, test_signals.py | main, CI tests | stays |
| `backend/engines/signals/amihud_illiquidity.py` | engines/signals/__init__.py | - | main, CI tests | stays |
| `backend/engines/signals/combiner.py` | engines/alpha_engine.py | test_alpha.py | main, CI tests | stays |
| `backend/engines/signals/iceberg_pressure.py` | engines/signals/__init__.py | - | main, CI tests | stays |
| `backend/engines/signals/idiosyncratic_vol.py` | engines/signals/__init__.py | - | main, CI tests | stays |
| `backend/engines/signals/mean_reversion.py` | engines/alpha_engine.py, engines/signals/__init__.py | test_alpha.py | main, CI tests | stays |
| `backend/engines/signals/momentum.py` | engines/alpha_engine.py, engines/signals/__init__.py | test_alpha.py | main, CI tests | stays |
| `backend/engines/signals/order_flow.py` | engines/alpha_engine.py, engines/signals/__init__.py | test_alpha.py | main, CI tests | stays |
| `backend/engines/signals/residual_reversal.py` | engines/signals/__init__.py | - | main, CI tests | stays |
| `backend/engines/signals/rsi_divergence.py` | engines/signals/__init__.py | - | main, CI tests | stays |
| `backend/engines/signals/spoof_reversal.py` | engines/signals/__init__.py | - | main, CI tests | stays |
| `backend/engines/signals/spread_momentum.py` | engines/signals/__init__.py | - | main, CI tests | stays |
| `backend/engines/signals/volume_surge.py` | engines/signals/__init__.py | - | main, CI tests | stays |
| `backend/engines/spoof_detector.py` | api/detections.py, data/orderbook_state.py | test_spoof_detector.py | main, CI tests | stays |
| `backend/engines/spread_tracker.py` | data/scheduler.py | test_microstructure.py | main, CI tests | stays |
| `backend/engines/vwap.py` | data/scheduler.py | test_microstructure.py | main, CI tests | stays |
| `backend/execution/__init__.py` | paper_digest.py, paper_runner.py, users/user_manager.py | load_test.py, test_cpp_python_integration.py, test_e2e_smoke.py, test_eod_scheduler.py, test_kite_broker.py, test_paper_engine.py | engine, CI tests | stays |
| `backend/execution/eod_scheduler.py` | - | test_cpp_python_integration.py, test_eod_scheduler.py | engine, CI tests | stays |
| `backend/execution/kite_broker.py` | - | test_kite_broker.py | CI tests | stays |
| `backend/execution/paper_engine.py` | paper_digest.py, paper_runner.py, users/user_manager.py | load_test.py, test_cpp_python_integration.py, test_e2e_smoke.py, test_paper_engine.py | engine, CI tests | stays |
| `backend/experiments/basket_backtest.py` | experiments/erratum_1_rerun.py, experiments/k12_restated.py, experiments/momentum_forward.py, experiments/momentum_runner.py, experiments/oos_basket.py, experiments/oos_exposure_diag.py, experiments/pit/simulator.py, sandbox/harness.py, sandbox/regime_diagnostic.py, scripts/rerun_v2.py | test_basket_backtest.py, test_momentum_12_1.py, test_momentum_forward.py, test_momentum_inputs.py, test_oos_basket.py, test_point_in_time_adv.py, test_simulate_rebalanced.py, test_simulate_trace.py | fwd, pit, CI tests | stays |
| `backend/experiments/cross_sectional_diagnostic.py` | experiments/monthly_rebalance_test.py, scripts/rerun_v2.py | - | - | stays |
| `backend/experiments/cross_sectional_experiment.py` | scripts/rerun_v2.py | - | - | stays |
| `backend/experiments/diagnostic_weight_check.py` | - | - | - | stays |
| `backend/experiments/erratum_1_rerun.py` | - | test_erratum_1_rerun.py | CI tests | stays |
| `backend/experiments/fetch_nifty50_data.py` | - | - | - | stays |
| `backend/experiments/intraday_signal_experiment.py` | - | - | - | stays |
| `backend/experiments/k12_restated.py` | - | - | - | stays |
| `backend/experiments/k_expansion_experiment.py` | experiments/intraday_signal_experiment.py, scripts/rerun_v2.py | - | - | stays |
| `backend/experiments/momentum_12_1.py` | experiments/momentum_forward.py, experiments/momentum_runner.py, experiments/pit/simulator.py | test_momentum_12_1.py, test_momentum_forward.py, test_momentum_runner.py | fwd, pit, CI tests | stays |
| `backend/experiments/momentum_forward.py` | - | test_momentum_forward.py | fwd, CI tests | stays |
| `backend/experiments/momentum_runner.py` | experiments/erratum_1_rerun.py, experiments/momentum_forward.py | test_erratum_1_rerun.py, test_momentum_runner.py | fwd, CI tests | stays |
| `backend/experiments/monthly_rebalance_test.py` | scripts/rerun_v2.py | - | - | stays |
| `backend/experiments/oos_basket.py` | experiments/k12_restated.py, experiments/momentum_runner.py, experiments/oos_exposure_diag.py, experiments/pit/report.py | test_oos_basket.py | fwd, pit, CI tests | stays |
| `backend/experiments/oos_exposure_diag.py` | - | - | - | stays |
| `backend/experiments/overnight_gap_experiment.py` | scripts/rerun_v2.py | - | - | stays |
| `backend/experiments/pit/__init__.py` | experiments/pit/aborts.py, experiments/pit/actions.py, experiments/pit/audit.py, experiments/pit/bhavcopy.py, experiments/pit/identity.py, experiments/pit/loader.py, experiments/pit/monthly_lists.py, experiments/pit/report.py, experiments/pit/runner.py, experiments/pit/sessions.py, experiments/pit/simulator.py, experiments/pit/views.py | archive_helpers.py, helpers.py, market_helpers.py, random_market.py, reference_simulator.py, test_aborts.py, test_actions.py, test_amendment_3.py, test_amendment_4.py, test_amendment_5.py, test_amendment_5_final.py, test_amendment_5_review.py, test_assembly.py, test_bhavcopy.py, test_holding_rules.py, test_identity.py, test_monthly_lists.py, test_runner.py, test_sessions.py, test_simulator.py, test_views.py, test_vs_brute_force.py, test_vs_reference.py | pit, CI tests | stays |
| `backend/experiments/pit/aborts.py` | experiments/pit/actions.py, experiments/pit/bhavcopy.py, experiments/pit/identity.py, experiments/pit/loader.py, experiments/pit/monthly_lists.py, experiments/pit/report.py, experiments/pit/runner.py, experiments/pit/sessions.py, experiments/pit/simulator.py | helpers.py, test_aborts.py, test_actions.py, test_amendment_3.py, test_amendment_4.py, test_amendment_5.py, test_amendment_5_final.py, test_amendment_5_review.py, test_assembly.py, test_bhavcopy.py, test_holding_rules.py, test_identity.py, test_monthly_lists.py, test_runner.py, test_sessions.py, test_vs_reference.py | pit, CI tests | stays |
| `backend/experiments/pit/actions.py` | experiments/pit/audit.py, experiments/pit/loader.py, experiments/pit/runner.py, experiments/pit/simulator.py | random_market.py, reference_simulator.py, test_actions.py, test_amendment_3.py, test_amendment_4.py, test_amendment_5.py, test_amendment_5_final.py, test_amendment_5_review.py, test_assembly.py, test_holding_rules.py, test_vs_brute_force.py | pit, CI tests | stays |
| `backend/experiments/pit/audit.py` | - | test_amendment_5.py, test_amendment_5_final.py, test_amendment_5_review.py | pit, CI tests | stays |
| `backend/experiments/pit/bhavcopy.py` | experiments/pit/actions.py, experiments/pit/loader.py, experiments/pit/simulator.py, experiments/pit/views.py | archive_helpers.py, helpers.py, market_helpers.py, random_market.py, test_amendment_3.py, test_bhavcopy.py, test_holding_rules.py, test_vs_brute_force.py | pit, CI tests | stays |
| `backend/experiments/pit/identity.py` | experiments/pit/aborts.py, experiments/pit/actions.py, experiments/pit/audit.py, experiments/pit/loader.py, experiments/pit/views.py | test_amendment_3.py, test_amendment_5_review.py, test_assembly.py, test_identity.py, test_monthly_lists.py, test_runner.py | pit, CI tests | stays |
| `backend/experiments/pit/inputs.py` | experiments/pit/loader.py, experiments/pit/runner.py, experiments/pit/simulator.py | market_helpers.py, random_market.py, reference_simulator.py, test_holding_rules.py, test_simulator.py, test_vs_brute_force.py, test_vs_reference.py | pit, CI tests | stays |
| `backend/experiments/pit/loader.py` | experiments/pit/runner.py | archive_helpers.py, test_amendment_4.py, test_amendment_5.py, test_amendment_5_review.py, test_runner.py | pit, CI tests | stays |
| `backend/experiments/pit/monthly_lists.py` | experiments/pit/actions.py, experiments/pit/audit.py, experiments/pit/loader.py | test_actions.py, test_amendment_3.py, test_monthly_lists.py | pit, CI tests | stays |
| `backend/experiments/pit/reader.py` | experiments/pit/actions.py, experiments/pit/audit.py, experiments/pit/loader.py, experiments/pit/runner.py | test_amendment_5.py, test_amendment_5_final.py, test_amendment_5_review.py | pit, CI tests | stays |
| `backend/experiments/pit/report.py` | experiments/pit/runner.py | test_amendment_4.py, test_runner.py, test_simulator.py | pit, CI tests | stays |
| `backend/experiments/pit/runner.py` | - | test_amendment_4.py, test_runner.py | pit, CI tests | stays |
| `backend/experiments/pit/sessions.py` | experiments/pit/loader.py | test_sessions.py | pit, CI tests | stays |
| `backend/experiments/pit/simulator.py` | experiments/pit/audit.py, experiments/pit/loader.py, experiments/pit/report.py, experiments/pit/runner.py | test_amendment_4.py, test_amendment_5.py, test_amendment_5_final.py, test_holding_rules.py, test_runner.py, test_simulator.py, test_vs_brute_force.py, test_vs_reference.py | pit, CI tests | stays |
| `backend/experiments/pit/views.py` | experiments/pit/actions.py, experiments/pit/runner.py, experiments/pit/simulator.py | test_amendment_3.py, test_assembly.py, test_views.py, test_vs_brute_force.py | pit, CI tests | stays |
| `backend/experiments/real_data_validation.py` | - | - | - | stays |
| `backend/experiments/run_real_backtest.py` | - | - | - | stays |
| `backend/experiments/run_real_data_experiment.py` | - | - | - | stays |
| `backend/experiments/universe_expansion_experiment.py` | experiments/k_expansion_experiment.py, scripts/rerun_v2.py | - | - | stays |
| `backend/experiments/weight_comparison.py` | - | - | - | stays |
| `backend/ha/__init__.py` | api/ha.py, api/health.py, api/regulatory.py, data/orderbook_state.py, data/scheduler.py, engines/fix_session.py, ha/recovery.py, main.py | test_ha.py | main, CI tests | stays |
| `backend/ha/journal.py` | api/ha.py, api/health.py, api/regulatory.py, data/orderbook_state.py, data/scheduler.py, engines/fix_session.py, ha/recovery.py, main.py | test_ha.py | main, CI tests | stays |
| `backend/ha/recovery.py` | main.py | test_ha.py | main, CI tests | stays |
| `backend/main.py` | - | test_detections_api.py, test_flow_api.py, test_health_api.py, test_heatmap_api.py, test_narrative_api.py, test_orderbook_api.py, test_signals_api.py | main, CI tests | stays |
| `backend/metrics.py` | data/scheduler.py, engines/alpha_engine.py, engines/iceberg_detector.py, engines/spoof_detector.py | test_metrics.py | main, CI tests | stays |
| `backend/models/__init__.py` | api/detections.py, api/flow.py, api/health.py, api/heatmap.py, api/narrative.py, api/orderbook.py, api/signals.py, data/nse_fetcher.py, data/orderbook_state.py, data/scheduler.py, engines/flow_engine.py, engines/heatmap_engine.py, engines/iceberg_detector.py, engines/spoof_detector.py | conftest.py, test_iceberg_detector.py | main, CI tests | stays |
| `backend/models/database.py` | - | - | - | stays |
| `backend/models/schemas.py` | api/detections.py, api/flow.py, api/health.py, api/heatmap.py, api/narrative.py, api/orderbook.py, api/signals.py, data/nse_fetcher.py, data/orderbook_state.py, data/scheduler.py, engines/flow_engine.py, engines/heatmap_engine.py, engines/iceberg_detector.py, engines/spoof_detector.py | conftest.py, test_iceberg_detector.py | main, CI tests | stays |
| `backend/monitoring/__init__.py` | - | test_health_check.py | CI tests | move to archive/health_check/ |
| `backend/monitoring/health_check.py` | - | test_health_check.py | CI tests | move to archive/health_check/ |
| `backend/paper_digest.py` | - | test_paper_digest.py | CI tests | stays |
| `backend/paper_runner.py` | - | test_paper_runner.py | CI tests | stays |
| `backend/paper_trading/__init__.py` | paper_trading/events.py, paper_trading/instruments.py, paper_trading/ledger.py, paper_trading/market_data.py, paper_trading/scheduler.py, paper_trading/scripts/paper_status.py, paper_trading/scripts/paper_stop.py, paper_trading/scripts/verify_connectivity.py, paper_trading/scripts/verify_port.py, paper_trading/strategy.py, paper_trading/token_store.py, paper_trading/upstox_client.py | test_harness.py | CI tests | stays |
| `backend/paper_trading/config.py` | paper_trading/events.py, paper_trading/instruments.py, paper_trading/ledger.py, paper_trading/market_data.py, paper_trading/scheduler.py, paper_trading/scripts/paper_status.py, paper_trading/scripts/paper_stop.py, paper_trading/scripts/verify_connectivity.py, paper_trading/scripts/verify_port.py, paper_trading/strategy.py, paper_trading/token_store.py, paper_trading/upstox_client.py | test_harness.py | CI tests | stays |
| `backend/paper_trading/costs.py` | paper_trading/scheduler.py | test_harness.py | CI tests | stays |
| `backend/paper_trading/events.py` | paper_trading/scheduler.py | test_harness.py | CI tests | stays |
| `backend/paper_trading/instruments.py` | paper_trading/scheduler.py, paper_trading/scripts/verify_connectivity.py | - | - | stays |
| `backend/paper_trading/ledger.py` | paper_trading/scheduler.py | - | - | stays |
| `backend/paper_trading/market_data.py` | paper_trading/scheduler.py, paper_trading/scripts/verify_port.py, paper_trading/strategy.py | test_harness.py | CI tests | stays |
| `backend/paper_trading/scheduler.py` | - | - | - | stays |
| `backend/paper_trading/scripts/paper_setup.py` | - | - | - | stays |
| `backend/paper_trading/scripts/paper_status.py` | - | - | - | stays |
| `backend/paper_trading/scripts/paper_stop.py` | - | - | - | stays |
| `backend/paper_trading/scripts/verify_connectivity.py` | - | - | - | stays |
| `backend/paper_trading/scripts/verify_port.py` | - | - | - | stays |
| `backend/paper_trading/strategy.py` | paper_trading/scheduler.py, paper_trading/scripts/verify_port.py | test_harness.py | CI tests | stays |
| `backend/paper_trading/token_store.py` | paper_trading/instruments.py, paper_trading/market_data.py, paper_trading/scheduler.py, paper_trading/scripts/paper_status.py, paper_trading/scripts/verify_connectivity.py | - | CI tests | stays |
| `backend/paper_trading/upstox_client.py` | paper_trading/scheduler.py, paper_trading/scripts/verify_connectivity.py | - | - | stays |
| `backend/risk/__init__.py` | paper_digest.py, paper_runner.py, users/user_manager.py | load_test.py, test_cpp_python_integration.py, test_e2e_smoke.py, test_paper_runner.py, test_risk_manager.py | engine, CI tests | stays |
| `backend/risk/risk_manager.py` | paper_digest.py, paper_runner.py, users/user_manager.py | load_test.py, test_cpp_python_integration.py, test_e2e_smoke.py, test_paper_runner.py, test_risk_manager.py | engine, CI tests | stays |
| `backend/sandbox/__init__.py` | experiments/basket_backtest.py, experiments/k12_restated.py, experiments/momentum_12_1.py, experiments/momentum_forward.py, experiments/momentum_runner.py, experiments/oos_basket.py, experiments/oos_exposure_diag.py, experiments/pit/audit.py, experiments/pit/loader.py, sandbox/compare_costs.py, sandbox/harness.py | test_costs.py, test_erratum_1_rerun.py, test_harness_plan.py, test_instruments.py, test_momentum_12_1.py, test_momentum_forward.py, test_momentum_inputs.py, test_oos_basket.py, test_point_in_time_adv.py, test_signal.py, test_simulate_rebalanced.py, test_simulate_trace.py, test_universe.py | fwd, pit, CI tests | stays |
| `backend/sandbox/adv_window_check.py` | - | - | - | stays |
| `backend/sandbox/basket_hypothesis.py` | sandbox/compare_costs.py, sandbox/harness.py | - | CI tests | stays |
| `backend/sandbox/compare_costs.py` | - | - | - | stays |
| `backend/sandbox/costs.py` | sandbox/compare_costs.py, sandbox/harness.py | test_costs.py | CI tests | stays |
| `backend/sandbox/harness.py` | - | test_harness_plan.py | CI tests | stays |
| `backend/sandbox/instruments.py` | sandbox/harness.py | test_instruments.py | CI tests | stays |
| `backend/sandbox/prices.py` | experiments/basket_backtest.py, experiments/k12_restated.py, experiments/momentum_12_1.py, experiments/momentum_forward.py, experiments/momentum_runner.py, experiments/oos_basket.py, experiments/oos_exposure_diag.py, sandbox/harness.py | test_momentum_12_1.py, test_momentum_forward.py, test_momentum_inputs.py, test_oos_basket.py, test_point_in_time_adv.py, test_simulate_rebalanced.py, test_simulate_trace.py | fwd, pit, CI tests | stays |
| `backend/sandbox/regime_diagnostic.py` | - | - | - | stays |
| `backend/sandbox/rs_signal.py` | experiments/basket_backtest.py, experiments/oos_basket.py, sandbox/harness.py | test_signal.py | fwd, pit, CI tests | stays |
| `backend/sandbox/universe.py` | experiments/basket_backtest.py, experiments/k12_restated.py, experiments/oos_exposure_diag.py, experiments/pit/audit.py, experiments/pit/loader.py, sandbox/harness.py | test_universe.py | fwd, pit, CI tests | stays |
| `backend/sandbox/upstox_sandbox.py` | sandbox/harness.py | test_harness_plan.py | CI tests | stays |
| `backend/strategy/__init__.py` | paper_runner.py, strategy/alpha_strategy.py | test_alpha_strategy.py, test_cpp_python_integration.py, test_e2e_smoke.py | engine, CI tests | stays |
| `backend/strategy/alpha_strategy.py` | paper_runner.py | test_alpha_strategy.py, test_cpp_python_integration.py, test_e2e_smoke.py | engine, CI tests | stays |
| `backend/strategy/base_strategy.py` | paper_runner.py, strategy/alpha_strategy.py | - | engine, CI tests | stays |
| `backend/users/__init__.py` | - | test_user_manager.py | CI tests | stays |
| `backend/users/user_manager.py` | - | test_user_manager.py | CI tests | stays |
| `backend/ws/binary_protocol.py` | api/websocket.py | test_binary_protocol.py | main, CI tests | stays |
| `benchmarks/run_benchmark.py` | - | - | - | stays |
| `engine/python/test_bridge.py` | - | - | engine | stays |
| `research/universe/check_price_coverage.py` | - | - | - | stays |
| `research/universe/check_sample.py` | research/universe/check_price_coverage.py | - | - | stays |
| `scripts/freeze_data.py` | scripts/rerun_v2.py | - | - | stays |
| `scripts/freeze_nse500_snapshot.py` | - | - | - | stays |
| `scripts/freeze_us_snapshot.py` | - | - | - | stays |
| `scripts/report/build_assets.py` | - | - | report | stays |
| `scripts/report/check_report.py` | scripts/report/build_assets.py | test_runner.py | report, CI tests | stays |
| `scripts/report/record_ci_tlc.py` | - | - | report | stays |
| `scripts/report/record_test_counts.py` | - | - | report | stays |
| `scripts/report/report_common.py` | scripts/report/build_assets.py, scripts/report/check_report.py, scripts/report/report_figures.py, scripts/report/report_readme.py, scripts/report/report_tables.py | - | report, CI tests | stays |
| `scripts/report/report_figures.py` | scripts/report/build_assets.py | - | report | stays |
| `scripts/report/report_readme.py` | scripts/report/build_assets.py, scripts/report/check_report.py | - | report, CI tests | stays |
| `scripts/report/report_tables.py` | scripts/report/build_assets.py, scripts/report/report_figures.py, scripts/report/report_readme.py | - | report, CI tests | stays |
| `scripts/reproduce.py` | scripts/report/record_test_counts.py | - | report | stays |
| `scripts/rerun_v2.py` | - | - | - | stays |
