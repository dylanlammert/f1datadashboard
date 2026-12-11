# 🏎️ F1 Data Dashboard

> This project is unofficial and not affiliated with any Formula 1 companies

Python desktop application built to simulate f1 races and view telemetry data in a graphical interface
 
![Python](https://img.shields.io/badge/python-3.10%2B-3776AB?logo=python&logoColor=white)
![PySide6](https://img.shields.io/badge/GUI-PySide6-41CD52?logo=qt&logoColor=white)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
![Platform](https://img.shields.io/badge/platform-windows%20%7C%20macOS%20%7C%20linux-lightgrey)
[![Last Commit](https://img.shields.io/github/last-commit/dylanlammert/f1datadashboard)](https://github.com/dylanlammert/f1datadashboard/commits/main)
[![Issues](https://img.shields.io/github/issues/dylanlammert/f1datadashboard)](https://github.com/dylanlammert/f1datadashboard/issues)
[![Stars](https://img.shields.io/github/stars/dylanlammert/f1datadashboard?style=social)](https://github.com/dylanlammert/f1datadashboard/stargazers)
[![PRs Welcome](https://img.shields.io/badge/PRs-welcome-brightgreen.svg)](CONTRIBUTING.md)
## Features

- Interactive race selection and dashboard
- Driver standings and lap-by-lap visualizations
- Lap time and pit stop comparisons
- Tyre strategy analysis
- Fuel consumption telemetry
- AI pit stop strategy recommendations
- AI pre-race finishing-position predictions
- Wet-weather driver performance analysis
- Race strategy simulations

Some newer features are available in open pull requests and may not yet be merged into main.

## Screenshots

## AI Pre-Race Predictions

Compare predicted finishing positions with actual race results.

![AI Pre-Race Predictions](screenshots/ai_predictions.png)

### Tyre Strategy: 2023 Bahrain Grand Prix

Visualize tyre compounds used by drivers across race laps.

![2023 Bahrain Tyre Strategy](screenshots/tyre_strategy_bahrain.png)

### Tyre Strategy: 2024 Canadian Grand Prix

Compare tyre usage during a race with changing weather conditions.

![2024 Canada Tyre Strategy](screenshots/tyre_strategy_canada.png)

## Installation

### Executable File

1. MacOS alpha build available, updates coming soon...

### Development
1. Clone the repository.
2. Open the project folder.
3. Install the required dependencies:

    `pip install -r requirements.txt` or `pip install -r requirements`

4. Start the application:

    `python main.py`

Race data must be available in the local SQLite database for historical analysis.

## Demo Information

Updated features live in main, stay tuned to see upcoming features
