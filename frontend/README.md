# QuantForge frontend

Live watchlist and price charts for the QuantForge backend.

## Setup

Install [Node.js](https://nodejs.org/) 22 or newer, then:

```
cd frontend
npm install
```

## Run

Start the backend first (see `backend/README.md`), then:

```
npm run dev
```

Open http://localhost:5173. The dev server forwards `/api` and `/ws` to the backend on port 8000. Click a symbol in the watchlist to chart it, and pick a strategy under Signals to see where it would have bought and sold. A backtest of that strategy appears under the chart. The Account panel at the top shows the paper account against the risk limits and has the emergency stop. The Robot panel below it starts and stops the robot and lists what it did and the orders it sent.

To point the page at a backend on another machine, set `VITE_API_URL`, for example `VITE_API_URL=http://100.64.0.2:8000 npm run dev`.

## Test

```
npm test
npm run typecheck
```
