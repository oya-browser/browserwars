// Describe the server-rendered report consistently to search engines and social clients.
import type { Metadata } from "next";
import type { Entry, Study } from "../results";
import { BRAND, CARD, DESCRIPTION, HOME, PUBLISHER, SECTION, TITLE, studyLink } from "./constants";

/** Include both text representations in HTML so crawlers can discover them from a single fetch. */
export const reportMetadata: Metadata = {
  metadataBase: new URL(HOME),
  title: TITLE, description: DESCRIPTION, publisher: PUBLISHER.name,
  alternates: {
    canonical: HOME,
    types: {
      "text/plain": [
        { title: "BrowserWars study index", url: SECTION.index },
        { title: "Full benchmark report", url: SECTION.report },
      ],
      "application/rss+xml": SECTION.feed,
    },
  },
  robots: { index: true, follow: true, "max-image-preview": "large", "max-snippet": -1 },
  openGraph: {
    type: "website", url: HOME, siteName: BRAND, locale: "en_US",
    title: TITLE, description: DESCRIPTION, images: [CARD],
  },
  twitter: { card: "summary_large_image", title: TITLE, description: DESCRIPTION, images: [CARD] },
};

const publisher = { "@id": `${PUBLISHER.url}#organization` };
const site = { "@id": `${HOME}#website` };
const report = { "@id": `${HOME}#report` };

/** Connect each dataset to its visible section, with its own coverage and qualification. */
function dataset(study: Study) {
  const url = studyLink(study.id);
  return {
    "@type": "Dataset", "@id": url, url, name: study.title,
    description: `${study.intro} ${study.caveat}`,
    creator: publisher, isAccessibleForFree: true,
    variableMeasured: study.metrics.map(metric => metric.label),
    measurementTechnique: studyLink("method"),
  };
}

/** Serialize inline JSON safely even if a future public title includes HTML. */
export function reportJson(entries: Entry[]) {
  const studies = entries.filter(study => study.status === "Measured");
  const graph = [
    { "@type": "Organization", ...publisher, ...PUBLISHER },
    { "@type": "WebSite", ...site, url: HOME, name: BRAND, publisher },
    {
      "@type": "WebPage", "@id": HOME, url: HOME, isPartOf: site, name: TITLE, inLanguage: "en",
      description: DESCRIPTION, publisher, image: CARD.url, mainEntity: report,
    },
    {
      "@type": "DataCatalog", ...report, url: HOME, name: TITLE, description: DESCRIPTION,
      publisher, dataset: studies.map(dataset),
    },
  ];
  return JSON.stringify({ "@context": "https://schema.org", "@graph": graph }).replace(/</g, "\\u003c");
}
