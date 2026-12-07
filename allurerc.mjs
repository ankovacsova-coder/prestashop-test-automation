// Allure Report 3 configuration (strategy 6.1, R-REP-03).
// One report and one history file per suite: ALLURE_SUITE selects the suite (default "local" for a
// local preview), DASHBOARD_SITE_DIR the root that is published to gh-pages (default allure-report/).
// The input is always the sanitized allure-dashboard-results/, never raw allure-results/.
import { env } from "node:process";
import { defineConfig } from "allure";

const suite = env.ALLURE_SUITE || "local";
if (!/^[a-z_]+$/.test(suite)) {
  throw new Error("ALLURE_SUITE must contain only lowercase letters and underscores");
}
const siteDir = env.DASHBOARD_SITE_DIR || "allure-report";

export default defineConfig({
  name: `PrestaShop TESENA tests - ${suite}`,
  output: `${siteDir}/reports/${suite}`,
  historyPath: `${siteDir}/dashboard-history/${suite}/history.jsonl`,
  plugins: {
    awesome: {
      options: {
        // Never singleFile: test data must stay in data files that the publish check scans.
        singleFile: false,
        reportLanguage: "en",
        groupBy: ["suite", "job"],
      },
    },
  },
});
