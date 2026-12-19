/*
 * Interactive System Demonstrations — single source of truth.
 *
 * Videos are hosted on YouTube. To publish a demo, set `status: 'published'`
 * and fill in `youtube.en` / `youtube.ja` with the YouTube video IDs.
 * Nothing else needs to change. `poster` is a 16:9 still in ./media/.
 * Local MP4 copies are NOT used by the page.
 */
window.CS_DEMOS = [
  {
    slug: 'asterion-causal-operations-platform',
    title: 'Asterion Causal Operations Platform',
    description: 'Connects causal inference, evidence-grounded causal claims, intervention comparison, and runtime governance in a traceable decision-making cycle — from equipment anomalies to controlled execution and knowledge updates.',
    tags: ['Causal Semantics', 'Decision Trace', 'Runtime Governance'],
    poster: 'media/causal-operations-en.jpg',
    posters: { en: 'media/causal-operations-en.jpg', ja: 'media/causal-operations-ja.jpg' },
    status: 'published',
    youtube: { en: '8bZ1vLRCLNM', ja: 'ETetMsCySSg' }
  },
  {
    slug: 'asterion-deal-desk',
    title: 'Asterion Deal Desk',
    description: 'A decision-trace demonstration for discount, commercial-term, and contract-exception approvals.',
    tags: ['Decision Trace', 'Commercial Decisions', 'Approval Authority'],
    poster: 'media/deal-desk-en.jpg',
    posters: { en: 'media/deal-desk-en.jpg', ja: 'media/deal-desk-ja.jpg' },
    status: 'published',
    youtube: { en: 'gtcx9ptmwGI', ja: '52J0R8i-cnk' }
  },
  {
    slug: 'asterion-plant-assurance-desk',
    title: 'Asterion Plant Assurance Desk',
    description: 'Connects inspection evidence, open punch items, approval authority, and commissioning conditions in one traceable decision on whether a unit may begin cold commissioning.',
    tags: ['Decision Trace', 'Operations', 'Commissioning'],
    status: 'published',
    linkOut: true, // thumbnail + links open YouTube in a new tab (no in-card embed)
    youtube: { en: 'r2QFo_XeuFw', ja: '3yFI-yyvK3k' }
  },
  {
    slug: 'semantic-digital-twin',
    title: 'System Twin: From Field Signals to Evidence',
    description: 'Shows how machine, material, and zone nodes contribute time-stamped evidence to a System Twin, so teams see what an anomaly may affect and what people should verify next.',
    tags: ['Physical AI', 'Manufacturing', 'Knowledge Flow'],
    poster: 'media/system-twin-en.jpg',
    posters: { en: 'media/system-twin-en.jpg', ja: 'media/system-twin-ja.jpg' },
    status: 'published',
    youtube: { en: 'Zp4dzG47dCg', ja: '6sURN1W_i-Q' }
  },
  {
    slug: 'evidence-grounded-operations-ai',
    title: 'Evidence-Grounded Operations AI',
    description: 'Answers equipment and quality inquiries from cited documents, hands high-risk cases to the designated approver, and records each inquiry and outcome in a Decision Trace.',
    tags: ['Manufacturing', 'Operations', 'Decision Trace'],
    poster: 'media/evidence-grounded-ops-en.jpg',
    posters: { en: 'media/evidence-grounded-ops-en.jpg', ja: 'media/evidence-grounded-ops-ja.jpg' },
    status: 'published',
    youtube: { en: 'NYCjlyZ95UE', ja: 'LxWecvVZFPI' }
  },
  {
    slug: 'rapid-prototyping-system',
    title: 'Rapid Prototyping System',
    description: 'Walks through turning an operational question into a testable workflow, a working prototype, and a field review, from fictional Practice Mode to a team’s own operational data.',
    tags: ['Rapid Prototyping', 'Operations'],
    poster: 'media/rapid-prototyping-en.jpg',
    posters: { en: 'media/rapid-prototyping-en.jpg', ja: 'media/rapid-prototyping-ja.jpg' },
    status: 'published',
    youtube: { en: 'yLptbPVsqb0', ja: 'BTVtRwZOnhI' }
  },
  {
    slug: 'ransomware-containment',
    title: 'Trust Infrastructure: Ransomware Containment',
    description: 'Shows why AI risk detection alone cannot authorize action: a trust envelope, delegated authority, and human approval gate containment, and every step is kept as one Decision Trace.',
    tags: ['Trust Infrastructure', 'Security', 'Decision Trace'],
    poster: 'media/ransomware-containment-en.jpg',
    posters: { en: 'media/ransomware-containment-en.jpg', ja: 'media/ransomware-containment-ja.jpg' },
    status: 'published',
    youtube: { en: 'NTBeWuOVEYs', ja: 'xQacI-FQvJk' }
  },
  {
    slug: 'retail-decision-studio',
    title: 'Retail Decision Studio',
    description: 'Compares store actions across placement, replenishment, waste prevention, and promotion within guardrails. Out-of-policy actions require Human Review; missing data stays Unknown; human-approved outcomes return to Decision Trace learning.',
    tags: ['Retail', 'Decision Trace', 'Human Decision'],
    status: 'published',
    linkOut: true, // thumbnail + links open YouTube in a new tab (no in-card embed)
    youtube: { en: 'f07iGbbvKPA', ja: 'Gxn3D4wLxcg' }
  },
  {
    slug: 'enterprise-hr-decision-support-studio',
    title: 'Enterprise HR Decision Support Studio',
    description: 'AI proposes hypotheses—not scores—for HR decisions; Unknown is never positive. HR reviews questions, Human Review gates consequential decisions, and anonymized outcomes inform learning.',
    tags: ['Enterprise HR', 'Decision Trace', 'Human Decision'],
    poster: 'media/enterprise-hr-decision-support-en.jpg',
    posters: { en: 'media/enterprise-hr-decision-support-en.jpg', ja: 'media/enterprise-hr-decision-support-ja.jpg' },
    status: 'published',
    youtube: { en: 'XOwDrqX0vOg', ja: 'uJgO9ah8o6Y' }
  }
];
