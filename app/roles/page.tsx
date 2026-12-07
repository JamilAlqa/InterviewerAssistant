import { listRoles } from "@/lib/db";
import { createRoleAction } from "../actions";
import RecruiterNav from "../RecruiterNav";

export const dynamic = "force-dynamic";

export default async function RolesPage({ searchParams }: { searchParams: Promise<{ created?: string; error?: string }> }) {
  const { created, error } = await searchParams;
  const roles = listRoles();
  return (
    <>
      <RecruiterNav />
      <main className="container">
        <h1>Role templates</h1>
        <p className="muted">The AI interviewer uses the description and criteria to decide what to ask and when to dig deeper.</p>

        <section className="card">
          <h2>New role template</h2>
          {created && <p style={{ color: "var(--ok)" }}>Role template added.</p>}
          {error && <p className="error">Please enter a title and at least one criterion.</p>}
          <form action={createRoleAction}>
            <label htmlFor="title">Title</label>
            <input id="title" name="title" required placeholder="Staff Platform Engineer" />
            <label htmlFor="description">Description</label>
            <textarea id="description" name="description" placeholder="What the role does, seniority, tech stack…" />
            <label htmlFor="criteria">Criteria, one per line as “Name: what good looks like”</label>
            <textarea
              id="criteria"
              name="criteria"
              required
              placeholder={"Kubernetes: has run production clusters and can explain scheduling and networking\nIncident response: has led incidents and written postmortems"}
            />
            <p style={{ marginTop: 16 }}><button type="submit">Add role template</button></p>
          </form>
        </section>

        {roles.map((r) => (
          <section className="card" key={r.id}>
            <h2>{r.title}</h2>
            <p>{r.description}</p>
            <ul>
              {r.criteria.map((c) => (
                <li key={c.name}><strong>{c.name}</strong>{c.description && `: ${c.description}`}</li>
              ))}
            </ul>
          </section>
        ))}
      </main>
    </>
  );
}
