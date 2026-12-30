import { useCallback, useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { createIaecMember, getIaecMembers, updateIaecMember } from "../../api/iaecApi";
import type { IAECMemberRecord } from "../../api/types";
import { getApiErrorMessage } from "../../api/errors";

export function IaecMembersPage() {
  const navigate = useNavigate();
  const [members, setMembers] = useState<IAECMemberRecord[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [statusMessage, setStatusMessage] = useState<string | null>(null);
  const [fullName, setFullName] = useState("");
  const [designation, setDesignation] = useState("");
  const [email, setEmail] = useState("");
  const [displayOrder, setDisplayOrder] = useState("0");
  const [editingMemberId, setEditingMemberId] = useState<number | null>(null);
  const [editingEmail, setEditingEmail] = useState("");

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      setMembers(await getIaecMembers(false));
    } catch (err) {
      setError(getApiErrorMessage(err));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  async function handleAdd(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    setStatusMessage(null);
    try {
      await createIaecMember({
        full_name: fullName.trim(),
        designation: designation.trim(),
        email: email.trim() || null,
        display_order: Number(displayOrder) || 0,
      });
      setFullName("");
      setDesignation("");
      setEmail("");
      setDisplayOrder("0");
      setStatusMessage("IAEC member added.");
      await load();
    } catch (err) {
      setError(getApiErrorMessage(err));
    }
  }

  async function toggleActive(member: IAECMemberRecord) {
    setError(null);
    setStatusMessage(null);
    try {
      await updateIaecMember(member.id, { active: !member.active });
      await load();
    } catch (err) {
      setError(getApiErrorMessage(err));
    }
  }

  async function handleSaveEmail(member: IAECMemberRecord) {
    setError(null);
    setStatusMessage(null);
    try {
      await updateIaecMember(member.id, { email: editingEmail.trim() || null });
      setEditingMemberId(null);
      setEditingEmail("");
      setStatusMessage(`Email updated for ${member.full_name}.`);
      await load();
    } catch (err) {
      setError(getApiErrorMessage(err));
    }
  }

  return (
    <div className="page-card">
      <header className="section-header">
        <h2>IAEC members</h2>
        <p>
          Statutory composition for Schedule V attendance sheets and automated protocol review ZIP
          emails. Add each member&apos;s email address below (Chairperson, Member Secretary, CPCSEA
          nominees, veterinarian, etc.) so submitted Form B ZIP packs can be emailed automatically.
        </p>
      </header>

      {error ? <p className="error-text">{error}</p> : null}
      {statusMessage ? <p className="muted-text">{statusMessage}</p> : null}

      <form className="form-grid" onSubmit={(e) => void handleAdd(e)}>
        <label>
          Full name
          <input value={fullName} onChange={(e) => setFullName(e.target.value)} required />
        </label>
        <label>
          Designation in IAEC
          <input
            value={designation}
            onChange={(e) => setDesignation(e.target.value)}
            placeholder="e.g. Member Secretary"
            required
          />
        </label>
        <label>
          Email address
          <input
            type="email"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            placeholder="member@example.org"
          />
        </label>
        <label>
          Display order
          <input
            type="number"
            value={displayOrder}
            onChange={(e) => setDisplayOrder(e.target.value)}
          />
        </label>
        <div className="wizard-actions">
          <button type="submit" className="btn-primary">
            Add member
          </button>
        </div>
      </form>

      {loading ? <p>Loading members…</p> : null}

      <table className="data-table">
        <thead>
          <tr>
            <th>Order</th>
            <th>Name</th>
            <th>Designation</th>
            <th>Email</th>
            <th>Status</th>
            <th>Actions</th>
          </tr>
        </thead>
        <tbody>
          {members.map((member) => (
            <tr key={member.id}>
              <td>{member.display_order}</td>
              <td>{member.full_name}</td>
              <td>{member.designation}</td>
              <td>
                {editingMemberId === member.id ? (
                  <div className="table-actions">
                    <input
                      type="email"
                      value={editingEmail}
                      onChange={(e) => setEditingEmail(e.target.value)}
                      placeholder="member@example.org"
                    />
                    <button
                      type="button"
                      className="btn-small"
                      onClick={() => void handleSaveEmail(member)}
                    >
                      Save
                    </button>
                    <button
                      type="button"
                      className="btn-small"
                      onClick={() => {
                        setEditingMemberId(null);
                        setEditingEmail("");
                      }}
                    >
                      Cancel
                    </button>
                  </div>
                ) : (
                  member.email || <span className="muted-text">Not set</span>
                )}
              </td>
              <td>{member.active ? "Active" : "Inactive"}</td>
              <td>
                <div className="table-actions">
                  {editingMemberId !== member.id ? (
                    <button
                      type="button"
                      className="btn-small"
                      onClick={() => {
                        setEditingMemberId(member.id);
                        setEditingEmail(member.email ?? "");
                      }}
                    >
                      {member.email ? "Edit email" : "Add email"}
                    </button>
                  ) : null}
                  <button
                    type="button"
                    className="btn-small"
                    onClick={() => void toggleActive(member)}
                  >
                    {member.active ? "Deactivate" : "Activate"}
                  </button>
                </div>
              </td>
            </tr>
          ))}
        </tbody>
      </table>

      <div className="wizard-actions">
        <button type="button" className="btn-secondary" onClick={() => navigate("/iaec-dashboard")}>
          Back to IAEC dashboard
        </button>
      </div>
    </div>
  );
}
