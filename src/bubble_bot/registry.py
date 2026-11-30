"""Versioned research definitions, not fitted market probabilities."""

HYPOTHESES = {
    "H01": (
        "Capital overbuild",
        "P04",
        "Capacity outpaces paid demand",
        "Utilization remains strong as funded capacity grows",
    ),
    "H02": (
        "Marginal capital returns",
        "P05",
        "Incremental cash returns deteriorate",
        "Capital productivity improves across reporting periods",
    ),
    "H03": (
        "Commoditization",
        "P06",
        "Effective prices fall faster than unit costs",
        "Quality-adjusted margins hold or improve",
    ),
    "H04": (
        "Enterprise ROI",
        "P05",
        "Production customer returns lag expectations",
        "Verified production ROI and renewals improve",
    ),
    "H05": (
        "External funding dependence",
        "P08",
        "Customer spending depends on new funding",
        "End-user cash receipts replace financing-dependent demand",
    ),
    "H06": (
        "Circular financing",
        "P08",
        "Supplier capital finances customer purchases",
        "Independent customer cash generation supports purchases",
    ),
    "H07": (
        "Credit contraction",
        "P07",
        "Refinancing access or terms deteriorate",
        "Comparable issuers refinance broadly on sustainable terms",
    ),
    "H08": (
        "Expectation reset",
        "P01",
        "Market expectations are being repriced",
        "Sustained broad recovery with improved cash expectations",
    ),
    "H09": (
        "Market reflexivity",
        "P10",
        "Liquidity or leverage amplifies damage",
        "Volatility normalizes and diversification recovers",
    ),
    "H10": (
        "Mechanical equity flows",
        "P09",
        "Supply and index flows obscure price discovery",
        "Post-event abnormal returns persist after mechanical flows",
    ),
    "H11": (
        "Investment contraction",
        "P04",
        "Actual funded capex, orders or projects contract",
        "Funded projects and new orders keep expanding",
    ),
    "H12": (
        "Macro contagion",
        "P11",
        "Deterioration spreads into broad credit and activity",
        "Stress stays isolated while broad credit and employment hold",
    ),
}
DEPENDENCIES = [("H05", "H07"), ("H06", "H05"), ("H07", "H11"), ("H11", "H12"), ("H03", "H02")]
PILLARS = {
    "P01": "Price damage / valuation",
    "P02": "Breadth / leadership",
    "P03": "Earnings reaction",
    "P04": "Investment / capacity",
    "P05": "Monetization / cash returns",
    "P06": "Pricing / competition",
    "P07": "Credit / refinancing",
    "P08": "Capital formation / funding",
    "P09": "IPO / passive flows",
    "P10": "Reflexivity / mechanics",
    "P11": "Macro transmission",
    "P12": "News / narrative",
}
LAYERS = {
    "Hyperscalers": ["MSFT", "AMZN", "GOOGL", "META", "ORCL"],
    "Accelerators": ["NVDA", "AMD"],
    "Manufacturing": ["TSM", "ASML"],
    "Memory / networks": ["MU", "AVGO", "ANET", "MRVL"],
    "Equipment / power": ["DELL", "VRT", "ETN", "CEG", "NRG"],
    "Applications": ["PLTR", "CRM", "NOW", "ADBE"],
    "Neoclouds": ["CRWV", "NBIS"],
}
STAGES = {
    0: "Emerging",
    1: "Expansion",
    2: "Reflexive expansion",
    3: "Capital efficiency weakens",
    4: "Market fracture",
    5: "Financing contracts",
    6: "Investment contracts",
    7: "Restructuring",
    8: "Recovery",
}
SCENARIOS = {
    "A": (
        "Sustainable expansion",
        "Improving cash productivity, funded expansion and broad market repair",
        ["H01", "H02", "H07", "H11"],
        -1,
    ),
    "B": (
        "Orderly normalization",
        "Valuations reset while financing and funded investment remain resilient",
        ["H07", "H11"],
        -1,
    ),
    "C": (
        "Prolonged valuation reset",
        "Equities lag without direct evidence of broad investment contraction",
        ["H08"],
        1,
    ),
    "D": (
        "Selective financing squeeze",
        "Weaker borrowers lose access while aggregate funded investment holds",
        ["H05", "H07"],
        1,
    ),
    "E": (
        "Infrastructure bust",
        "Actual capex, supplier orders and funded project commitments decline",
        ["H01", "H07", "H11"],
        1,
    ),
    "F": (
        "Bust with contagion",
        "Investment contraction spreads into broad credit and real activity",
        ["H11", "H12"],
        1,
    ),
}
EPISODES = [
    ("GFC", "2007-01-01", "2009-12-31", "Credit / balance sheets"),
    ("European debt stress", "2010-01-01", "2012-12-31", "Sovereign credit"),
    ("Energy investment reset", "2014-01-01", "2016-12-31", "Capacity / commodity prices"),
    ("2017 expansion control", "2017-01-01", "2017-12-31", "Successful expansion"),
    ("2018 correction", "2018-01-01", "2018-12-31", "Rates / expectations"),
    ("Pandemic shock", "2020-01-01", "2020-06-30", "Liquidity / external shock"),
    ("2020-21 recovery control", "2020-07-01", "2021-12-31", "Successful recovery"),
    ("2022 growth reset", "2022-01-01", "2022-12-31", "Rates / expectations"),
    ("2023 recovery control", "2023-01-01", "2023-12-31", "Successful recovery"),
    ("2024 ordinary correction", "2024-01-01", "2024-12-31", "Correction / expansion"),
]
UNAVAILABLE_ANALOGS = ["Japan 1985-1992", "Dot-com / telecom 1995-2003", "Survivor-free solar / EV / shale cohorts"]
