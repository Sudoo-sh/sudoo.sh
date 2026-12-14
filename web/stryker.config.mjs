// Mutation testing for the web app (CONTRIBUTING.md "Test first, and mutation testing"). Starts with pure modules
// that have focused Node tests; add a module here when it gets tests. No break threshold until a baseline exists.
export default {
  testRunner: "vitest",
  coverageAnalysis: "perTest",
  reporters: ["clear-text", "progress", "html", "json"],
  htmlReporter: { fileName: "reports/mutation/index.html" },
  jsonReporter: { fileName: "reports/mutation/mutation.json" },
  mutate: ["src/lib/naming.ts", "src/lib/fuzzy.ts"],
  thresholds: { high: 90, low: 70, break: null },
  tempDirName: ".stryker-tmp",
  // the TypeScript in this repo has no JavaScript API for Stryker's tsconfig rewrite; Vitest needs none
  tsconfigFile: "tsconfig.stryker-none.json",
};
