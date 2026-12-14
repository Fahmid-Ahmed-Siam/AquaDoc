# Model evaluation notes

Values below are copied from the supplied `models/metrics.json`; they are not newly reproduced in this packaging step.

- Full-feature virtual DO Ridge model: RMSE 1.0307, MAE 0.8824, R² 0.6076.
- Pond-specific virtual DO model: RMSE 4.1268, MAE 3.3635, R² -0.2559.
- Risk classifier: accuracy 0.9873, macro-F1 0.9871.
- Two-hour early-warning regression: RMSE 1.1901, MAE 0.8052, R² 0.8581.
- Persistence baseline for the same horizon: RMSE 1.0991, MAE 0.6335, R² 0.8790.

The persistence baseline is better than the early-warning regression on the listed metrics. The negative R² for the pond-specific virtual DO model indicates weak generalization on its reported test split. The high risk-classifier score should be checked for label construction, leakage, and split design. These results require independent validation with real pond measurements before being used for operational decisions.
