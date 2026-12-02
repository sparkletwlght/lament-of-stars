# Matchmaking model

The v2 feature builder, blood-type compatibility rules, training script,
dataset, and model artifacts are kept in this directory. The application loads
`destiny_match_model.joblib` and uses `matching_features.py` to construct
inference inputs. `goldar_compat.py` contains the blood-type score matrix and
entertainment archetypes used in compatibility explanations.

Run training from the project root:

```powershell
python -m model.train_model
```

Training reads `lament_of_stars_dataset_v2.csv` and writes the refreshed
`destiny_match_model.joblib` and `training_evaluation_report.png` here.

`model_match.pkl` and `amour_fatal_dataset.csv` are retained legacy artifacts;
the application and v2 training script do not load them.
