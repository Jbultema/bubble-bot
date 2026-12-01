"""Read-only desktop/mobile acceptance checks. Never triggers data refresh or trades."""

import json
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "reports/browser"


def main():
    OUTPUT.mkdir(parents=True, exist_ok=True)
    results = []
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(
            executable_path="/Applications/Google Chrome.app/Contents/MacOS/Google Chrome", headless=True
        )
        for size, viewport in (("desktop", {"width": 1440, "height": 1050}), ("mobile", {"width": 390, "height": 844})):
            page = browser.new_page(viewport=viewport, device_scale_factor=1)
            errors = []
            page.on("pageerror", lambda error, errors=errors: errors.append(str(error)))

            def check(label, page=page, errors=errors, size=size):
                page.wait_for_timeout(900)
                assert not page.locator('[data-testid="stException"]').count(), page.locator("body").inner_text()
                assert not errors, errors
                assert not page.evaluate("document.documentElement.scrollWidth > window.innerWidth + 2"), (size, label)
                page.screenshot(path=str(OUTPUT / f"{size}-{label}.png"), full_page=True)
                results.append({"viewport": size, "view": label, "status": "passed"})
                print(size, label, "passed", flush=True)

            for view in ("read", "damage", "economics", "scenarios", "history", "ledger", "lab", "ecosystem"):
                page.goto("http://127.0.0.1:8517/?view=" + view)
                page.get_by_text("Advisory research only.", exact=False).wait_for(timeout=45000)
                page.wait_for_timeout(800)
                assert not page.locator('[data-testid="stException"]').count(), page.locator("body").inner_text()
                assert not errors, errors
                overflow = page.evaluate("document.documentElement.scrollWidth > window.innerWidth + 2")
                assert not overflow, (size, view, "horizontal overflow")
                if view in {"read", "damage", "scenarios", "history"}:
                    assert page.locator(".js-plotly-plot").count() > 0, (size, view, "missing chart")
                check(view)
                if view == "economics":
                    assert "MSFT" in page.locator("body").inner_text() and "AMZN" in page.locator("body").inner_text()
                if view == "lab":
                    page.get_by_role("combobox", name="Historical case").click()
                    page.get_by_role("combobox", name="Historical case").fill("semiconductor shortage")
                    page.get_by_role("option", name="semiconductor shortage unwind 2021 2024", exact=True).click()
                    page.wait_for_timeout(1800)
                    assert page.locator(".js-plotly-plot").count() >= 2
                    page.locator(".js-plotly-plot").first.scroll_into_view_if_needed()
                    check("lab-warning-path")
                    page.locator(".js-plotly-plot").last.scroll_into_view_if_needed()
                    check("lab-portfolio-path")
                options = {
                    "damage": ["Credit", "Breadth"],
                    "history": ["Warning usefulness", "Cycle Tracker"],
                    "ledger": ["Source ledger", "Thesis history", "Data quality"],
                    "lab": ["Warning scorecards", "Historical placement", "Cycle Tracker audit", "Source quality"],
                }.get(view, [])
                for option in options:
                    page.get_by_text(option, exact=True).first.click()
                    check(view + "-" + option.lower().replace(" ", "-"))
                if view == "read":
                    page.locator('[data-testid="stMain"]').evaluate("e => e.scrollTop = 950")
                    check("read-lower")
            page.goto("http://127.0.0.1:8512/?workspace=desk&section=daily")
            page.get_by_role("heading", name="Daily brief", exact=True).wait_for(timeout=60000)
            page.get_by_text("The structural cycle is a different question", exact=True).wait_for(timeout=60000)
            page.get_by_text("Daily readout with structural supplement", exact=True).wait_for(timeout=60000)
            assert page.get_by_text("Daily readout with structural supplement", exact=True).count() == 1
            check("portfolio-lab-daily")
            page.goto("http://127.0.0.1:8512/?workspace=desk&section=markets")
            page.get_by_role("heading", name="Market evidence", exact=True).wait_for(timeout=60000)
            page.get_by_text("Structural cycle", exact=True).click()
            page.get_by_text("The structural cycle is a different question", exact=True).wait_for(timeout=60000)
            check("portfolio-lab-structural")
            page.close()
        browser.close()
    (OUTPUT / "checks.json").write_text(json.dumps(results, indent=2) + "\n")


if __name__ == "__main__":
    main()
