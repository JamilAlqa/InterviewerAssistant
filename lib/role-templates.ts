import type { Criterion } from "./types";

// Starter role templates seeded into an empty database. Edit freely in the app.
export const ROLE_TEMPLATES: { title: string; description: string; criteria: Criterion[] }[] = [
  {
    title: "Senior Backend Engineer",
    description:
      "Designs, builds and operates server-side systems and APIs. 5+ years of experience; owns services end to end and mentors others.",
    criteria: [
      { name: "System design", description: "Can design scalable, reliable services and explain trade-offs (data stores, caching, queues, consistency)." },
      { name: "Hands-on depth", description: "Gives concrete examples of code they wrote, bugs they fixed and decisions they made, not just team outcomes." },
      { name: "Production ownership", description: "Experience with monitoring, incidents, on-call, performance and debugging in production." },
      { name: "Data and APIs", description: "Solid with relational databases, schema design, API design and versioning." },
      { name: "Collaboration and leadership", description: "Mentoring, code review, working with product and other teams, handling disagreement." },
    ],
  },
  {
    title: "Frontend Engineer",
    description:
      "Builds user-facing web applications with modern frameworks, with care for performance, accessibility and UX.",
    criteria: [
      { name: "Framework expertise", description: "Depth in React (or similar), state management, component design." },
      { name: "Web fundamentals", description: "HTML, CSS, browser rendering, networking, accessibility." },
      { name: "Performance", description: "Can find and fix slow pages, bundle size issues, rendering bottlenecks." },
      { name: "Product sense", description: "Works well with designers, cares about UX details and edge cases." },
      { name: "Testing and quality", description: "Approach to testing, code review and preventing regressions." },
    ],
  },
  {
    title: "Data Engineer",
    description:
      "Builds and maintains data pipelines, warehouses and the tooling analysts and ML teams rely on.",
    criteria: [
      { name: "Pipelines", description: "Batch and streaming pipelines, orchestration (e.g. Airflow, Dagster), idempotency and backfills." },
      { name: "SQL and modeling", description: "Strong SQL, dimensional modeling, warehouse design (Snowflake, BigQuery, Redshift, etc.)." },
      { name: "Data quality", description: "Testing, monitoring and handling bad or late data." },
      { name: "Scale and cost", description: "Partitioning, performance tuning, controlling compute cost." },
      { name: "Stakeholders", description: "Working with analysts, data scientists and product to define requirements." },
    ],
  },
  {
    title: "DevOps / Site Reliability Engineer",
    description:
      "Keeps infrastructure reliable, automated and secure; builds CI/CD and owns observability and incident response.",
    criteria: [
      { name: "Cloud and infrastructure as code", description: "AWS/GCP/Azure, Terraform or similar, networking basics." },
      { name: "Containers and orchestration", description: "Docker, Kubernetes, deployment strategies." },
      { name: "Observability and incidents", description: "Metrics, logs, tracing, alerting, running incidents and postmortems." },
      { name: "CI/CD and automation", description: "Build pipelines, release processes, scripting." },
      { name: "Security and reliability", description: "SLOs, capacity planning, least privilege, secrets management." },
    ],
  },
  {
    title: "Machine Learning Engineer",
    description:
      "Takes ML models from experiment to production, including LLM-based features, evaluation and serving.",
    criteria: [
      { name: "ML fundamentals", description: "Model selection, training, overfitting, metrics and their trade-offs." },
      { name: "Production ML", description: "Serving, latency, monitoring drift, retraining pipelines." },
      { name: "LLM applications", description: "Prompting, retrieval, evaluation of LLM features, cost and latency control." },
      { name: "Software engineering", description: "Writes maintainable, tested code, not just notebooks." },
      { name: "Impact", description: "Can tie model work to product or business outcomes." },
    ],
  },
];
