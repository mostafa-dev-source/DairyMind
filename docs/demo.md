
# Combined industrial crisis demo

Start the app, open Hayat Dairy as Supervisor and use **Simulation Control → Reset** for a fresh run. If a previous walkthrough depleted the shared offer, sign in as Safa Milkworks, reset its virtual factory, and switch back to Hayat Dairy. Factory reset opens a new synthetic run; historical audit and completed marketplace ledger entries remain available.

1. In **Executive Overview**, select **Load crisis demo**. The combined scenario uses a 48°C forecast peak, higher demand, degraded refrigeration, reduced raw availability and a delayed supplier route. The clock stays paused.
2. Open **Climate Intelligence**. Verify the labeled synthetic forecast peak, projected zone temperatures and estimated cooling load.
3. Inspect **Live 3D Factory**. Select the cold storage or tank zone and switch between Thermal, Equipment Health and Predicted Temperature. The simulated efficiency loss appears in the equipment view and influences the projected temperatures.
4. Open **Sales Forecasting** and **Production Planning**. Compare product demand, model scorecards, available raw milk and constrained production. Check the inbound effects in **Crisis Intelligence**.
5. Open **Decision Center**. Read the Supervisor plan, then approve the pending action to source released milk from Safa Milkworks. This stages a bilateral request in the marketplace with Hayat's approval.
6. Switch the company to **Safa Milkworks** as Supervisor. In **Industrial Marketplace**, inspect quality and the pending transaction, then select **Approve transfer**. Both inventories and ledger entries update in the same transaction. Switch back to Hayat Dairy and verify the completed request and increased released raw stock.
7. Return to **Decision Center**. Review and approve the refreshed production plan if the cold-chain controller permits it. If you changed the scenario to a stronger fault, review the safety hold instead.
8. Open **Simulation Control** and select **Step 6 hours**. Predictive cooling executes inside the simulator. The approved production order runs if revalidated. Virtual sensors, energy totals, inventory and sales update.
9. Inspect **Waste Intelligence** and **Smart Recovery**. Opportunities are conditional on the current inventory and QA status. Queue a simulated recovery and approve it in **Decision Center** if the selected route is feasible.
10. In **Reports and Analytics**, run the 48-hour comparison and download JSON if needed. The comparison starts from identical fixtures in separate timelines. The report includes absolute and percentage changes and states its assumptions.

For explicit fault validation, apply **Refrigeration failure** or inject a cold-storage sensor failure in a custom scenario. Step forward and inspect the sensor indicator, QA status, independent fallback cooling and production hold. **Emergency stop** pauses execution and requires a Supervisor to clear.
