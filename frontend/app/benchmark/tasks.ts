// These are synthetic training scenarios. No patient records or account data belong in a report.
/** Portal names double as stable keys in the paired evaluations. */
export const tasks = {
  Availity: "Select the payer, find the member and route the imaging request to the correct vendor.",
  Carelon: "Complete the order, answer the clinical questions and attach the mock notes.",
  RadMD: "Match the member, physician and facility, submit the exam and retrieve its tracking number.",
} as const;
