# F1 Data Dashboard

A Formula 1 data analytics dashboard built with Python, FastF1, SQLite, PySide6, and Matplotlib.

The application helps users explore historical races, analyze driver performance, visualize tyre strategies, and examine AI-based race predictions.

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

### AI Pre-Race Predictions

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

1. Coming soon :tm:

### Development
1. Clone the repository.
2. Open the project folder.
3. Install the required dependencies:

    `pip install -r requirements.txt` or `pip install -r requirements`

4. Start the application:

    python main.py

Race data must be available in the local SQLite database for historical analysis.

## Demo Information

Recommended races for the presentation:

- 2023 Bahrain Grand Prix: AI pit stop strategy and tyre strategy
- 2024 Canadian Grand Prix: Wet-weather analysis and tyre strategy

A prepared 10-race demo database and pretrained prediction model have been tested locally. These files are distributed separately, subject to the team's approval.

See pull request #154 for the detailed demo setup guide.

## Development

The project includes contributions covering data ingestion, database management, interactive UI components, race analytics, and machine learning.

Updated features live in main, stay tuned to see upcoming features
