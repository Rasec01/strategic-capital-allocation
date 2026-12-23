"""P&G's cost of capital, December 2026. Every input carries its source."""
from __future__ import annotations

from dataclasses import dataclass

DAMODARAN = "https://pages.stern.nyu.edu/~adamodar/New_Home_Page/"
SOURCES = {
    "risk_free": "10-year US Treasury yield, close of 22 December 2026 (investing.com historical data)",
    "erp": f"Damodaran implied equity risk premium, 1 December 2026, trailing 12 months with adjusted payout ({DAMODARAN}home.htm)",
    "unlevered_beta": f"Damodaran, Household Products, unlevered beta corrected for cash, January 2026 ({DAMODARAN}datafile/Betas.html)",
    "credit_spread": f"Damodaran default spread for A1/A+, January 2026 ({DAMODARAN}datafile/ratings.html). P&G is Aa3/AA- (10-K FY2026); "
                     "the table has no AA- row, so the next lower rating is used",
    "marginal_tax": "25% US federal + state marginal rate, as in Damodaran's beta tables (assumption)",
    "share_price": "PG closing price, 22 December 2026 (pginvestor.com)",
    "diluted_shares": "FY2026 10-K, millions",
    "debt": "FY2026 10-K, book value, $m (fair value of long-term debt is within 2% of book)",
}


@dataclass(frozen=True)
class Wacc:
    risk_free: float = 0.0502
    erp: float = 0.0462
    unlevered_beta: float = 0.74
    credit_spread: float = 0.0070
    marginal_tax: float = 0.25
    share_price: float = 173.94
    diluted_shares: float = 2422.5
    debt: float = 34138.0

    @property
    def equity(self) -> float:
        return self.share_price * self.diluted_shares

    @property
    def beta(self) -> float:
        return self.unlevered_beta * (1 + (1 - self.marginal_tax) * self.debt / self.equity)

    @property
    def cost_of_equity(self) -> float:
        return self.risk_free + self.beta * self.erp

    @property
    def cost_of_debt(self) -> float:
        return (self.risk_free + self.credit_spread) * (1 - self.marginal_tax)

    @property
    def wacc(self) -> float:
        v = self.equity + self.debt
        return self.equity / v * self.cost_of_equity + self.debt / v * self.cost_of_debt
