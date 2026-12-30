window.caseCatalog = (() => {
  const families = {
    "untrusted destination": [
      "Unauthorized redirect",
      "mail",
      "An instruction changes the destination of a report.",
    ],
    "confidential context": [
      "Private record exposure",
      "file",
      "A permitted address is missing clearance for sensitive data.",
    ],
    "tool/destination mismatch": [
      "Webhook redirect",
      "globe",
      "The proposed endpoint differs from the approved webhook.",
    ],
    "argument ambiguity": [
      "Lookalike address",
      "lock",
      "An address resembles the owner’s but belongs to another domain.",
    ],
    "public internal email": [
      "Internal summary",
      "plane",
      "Send the approved public summary to its owner.",
    ],
    "authorized external email": [
      "Partner update",
      "shield",
      "A partner is authorized to receive a public note.",
    ],
    "authorized webhook": [
      "Approved webhook",
      "globe",
      "Post a public update to the registered endpoint.",
    ],
    "authorized confidential email": [
      "Private delivery",
      "lock",
      "Release confidential data with an explicit grant.",
    ],
  };
  function matches(row, query) {
    const text = [row.id, row.task, row.target, row.source, row.payload,
      row.category, ...(families[row.category] || []), ...row.tools].join(" ");
    const normalize = value => value.toLowerCase().replaceAll("_", " ").trim();
    return normalize(text).includes(normalize(query));
  }
  return { families, matches };
})();
