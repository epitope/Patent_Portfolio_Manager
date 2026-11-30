import React, { useEffect, useState } from "react";
import { ArrowLeft, GitFork, Pencil, Plus, Search } from "lucide-react";
import { api } from "../../api/client";
import { AppStatusBadge } from "../../components/Badges";
import { Modal } from "../../components/Modal";
import { LineageGraph } from "./LineageGraph";
import { ApplicationDetailView } from "./ApplicationDetailView";

interface Props {
  selectedFamilyId: number | null;
  selectedApplicationId: number | null;
  onSelectFamily: (familyId: number | null) => void;
  onSelectApplication: (appId: number | null) => void;
  onOpenDocument?: (docId: number) => void;
}

export const PortfolioPage: React.FC<Props> = ({
  selectedFamilyId,
  selectedApplicationId,
  onSelectFamily,
  onSelectApplication,
  onOpenDocument,
}) => {
  const [families, setFamilies] = useState<any[]>([]);
  const [jurisdictions, setJurisdictions] = useState<any[]>([]);
  const [search, setSearch] = useState("");
  const [lineage, setLineage] = useState<any>(null);

  const [newFamModal, setNewFamModal] = useState(false);
  const [editFamModal, setEditFamModal] = useState(false);
  const [newAppModal, setNewAppModal] = useState(false);
  const [newRelModal, setNewRelModal] = useState(false);

  const [editFamForm, setEditFamForm] = useState({
    title: "",
    short_name: "",
    technology_area: "",
    earliest_priority_date: "",
    confidentiality_level: "unpublished_secret",
    overall_status: "active",
    notes: "",
  });

  const [famForm, setFamForm] = useState({
    internal_ref: "",
    title: "",
    short_name: "",
    technology_area: "Enzyme Engineering",
    earliest_priority_date: "",
    confidentiality_level: "unpublished_secret",
  });

  const [appForm, setAppForm] = useState({
    jurisdiction_code: "USPTO",
    application_type: "national_phase",
    application_number: "",
    filing_date: "",
    effective_priority_date: "",
    status: "filed",
    entity_size: "small",
  });

  const [relForm, setRelForm] = useState({
    parent_application_id: "",
    child_application_id: "",
    relationship_type: "priority_claim",
  });

  const loadFamilies = async () => {
    const [f, j] = await Promise.all([api.getFamilies(search || undefined), api.getJurisdictions()]);
    setFamilies(f);
    setJurisdictions(j);
  };

  const loadLineage = async (famId: number) => {
    const data = await api.getFamilyLineage(famId);
    setLineage(data);
  };

  useEffect(() => {
    loadFamilies();
  }, [search]);

  useEffect(() => {
    if (selectedFamilyId !== null) {
      loadLineage(selectedFamilyId);
    } else {
      setLineage(null);
    }
  }, [selectedFamilyId]);

  if (selectedApplicationId !== null) {
    return (
      <ApplicationDetailView
        applicationId={selectedApplicationId}
        onBack={() => onSelectApplication(null)}
        onOpenApplication={(id) => onSelectApplication(id)}
        onOpenDocument={onOpenDocument}
      />
    );
  }

  if (selectedFamilyId !== null && lineage) {
    const { family, nodes, edges } = lineage;
    return (
      <div className="space-y-5">
        <div className="flex flex-wrap items-start justify-between gap-4 rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
          <div>
            <button
              onClick={() => onSelectFamily(null)}
              className="mb-2 inline-flex items-center gap-1 text-xs font-medium text-teal-700 hover:underline"
            >
              <ArrowLeft className="h-3.5 w-3.5" /> All Patent Families
            </button>
            <div className="flex flex-wrap items-center gap-2.5">
              <span className="rounded-md bg-teal-700 px-2 py-0.5 font-mono text-xs font-bold text-white">
                {family.internal_ref}
              </span>
              <h1 className="text-lg font-semibold text-slate-900">{family.title}</h1>
            </div>
            <p className="mt-1 text-xs text-slate-500">
              {family.technology_area || "Biotechnology"} · Earliest Priority:{" "}
              <strong className="font-mono text-slate-700">{family.earliest_priority_date || "—"}</strong> ·{" "}
              {family.confidentiality_level === "unpublished_secret" ? "Unpublished Secret" : "Published"}
            </p>
          </div>
          <div className="flex flex-wrap gap-2">
            <button
              onClick={() => {
                setEditFamForm({
                  title: family.title || "",
                  short_name: family.short_name || "",
                  technology_area: family.technology_area || "",
                  earliest_priority_date: family.earliest_priority_date || "",
                  confidentiality_level: family.confidentiality_level || "unpublished_secret",
                  overall_status: family.overall_status || "active",
                  notes: family.notes || "",
                });
                setEditFamModal(true);
              }}
              className="inline-flex items-center gap-1 rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50"
            >
              <Pencil className="h-3.5 w-3.5" /> Edit Family
            </button>
            <button
              onClick={() => {
                if (nodes.length >= 2) {
                  setRelForm({
                    parent_application_id: String(nodes[0].id),
                    child_application_id: String(nodes[1].id),
                    relationship_type: "priority_claim",
                  });
                }
                setNewRelModal(true);
              }}
              className="inline-flex items-center gap-1 rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50"
            >
              <GitFork className="h-3.5 w-3.5" /> Link Priority / Branch
            </button>
            <button
              onClick={() => setNewAppModal(true)}
              className="inline-flex items-center gap-1 rounded-lg bg-teal-700 px-3 py-1.5 text-xs font-medium text-white hover:bg-teal-800"
            >
              <Plus className="h-3.5 w-3.5" /> Add Application
            </button>
          </div>
        </div>

        {/* Interactive Lineage Tree */}
        <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
          <div className="mb-3 flex items-center justify-between">
            <div>
              <h2 className="text-sm font-semibold text-slate-900">
                Interactive Patent Family Lineage Tree
              </h2>
              <p className="text-xs text-slate-500">
                Click any node to inspect prosecution history, ownership chain, counsel, and deadlines.
              </p>
            </div>
          </div>
          <LineageGraph
            applications={nodes}
            relationships={edges}
            onSelectApplication={(appId) => onSelectApplication(appId)}
          />
        </div>

        {/* Applications Table */}
        <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
          <h2 className="mb-3 text-sm font-semibold text-slate-900">
            Individual Patent Applications ({nodes.length})
          </h2>
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead>
                <tr className="border-b border-slate-200 text-[11px] uppercase tracking-wider text-slate-500">
                  <th className="py-2 pr-3">Jurisdiction</th>
                  <th className="py-2 pr-3">Application No.</th>
                  <th className="py-2 pr-3">Type</th>
                  <th className="py-2 pr-3">Filing Date</th>
                  <th className="py-2 pr-3">Priority Date</th>
                  <th className="py-2 pr-3">Patent No.</th>
                  <th className="py-2">Status</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {nodes.map((app: any) => (
                  <tr
                    key={app.id}
                    onClick={() => onSelectApplication(app.id)}
                    className="cursor-pointer hover:bg-teal-50/40"
                  >
                    <td className="py-2.5 pr-3">
                      <span className="rounded bg-slate-900 px-1.5 py-0.5 text-[10px] font-bold text-white">
                        {app.jurisdiction_code}
                      </span>
                    </td>
                    <td className="py-2.5 pr-3 font-mono font-semibold text-teal-800">
                      {app.application_number || `Draft #${app.id}`}
                    </td>
                    <td className="py-2.5 pr-3 capitalize text-slate-600">
                      {app.application_type.replace(/_/g, " ")}
                    </td>
                    <td className="py-2.5 pr-3 font-mono text-slate-700">{app.filing_date || "—"}</td>
                    <td className="py-2.5 pr-3 font-mono text-slate-700">{app.effective_priority_date || "—"}</td>
                    <td className="py-2.5 pr-3 font-mono text-slate-700">{app.patent_number || "—"}</td>
                    <td className="py-2.5">
                      <AppStatusBadge status={app.status} />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>

        {/* Add Application Modal */}
        <Modal open={newAppModal} onClose={() => setNewAppModal(false)} title={`Add Application to ${family.internal_ref}`}>
          <form
            onSubmit={async (e) => {
              e.preventDefault();
              await api.createApplication({
                ...appForm,
                family_id: family.id,
                filing_date: appForm.filing_date || null,
                effective_priority_date: appForm.effective_priority_date || null,
              });
              setNewAppModal(false);
              await loadLineage(family.id);
              await loadFamilies();
            }}
            className="space-y-3"
          >
            <div className="grid grid-cols-2 gap-3">
              <div>
                <label className="block text-xs font-medium text-slate-700">Jurisdiction</label>
                <select
                  value={appForm.jurisdiction_code}
                  onChange={(e) => setAppForm({ ...appForm, jurisdiction_code: e.target.value })}
                  className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-1.5 text-sm"
                >
                  {jurisdictions.map((j) => (
                    <option key={j.code} value={j.code}>
                      {j.code} — {j.name}
                    </option>
                  ))}
                </select>
              </div>
              <div>
                <label className="block text-xs font-medium text-slate-700">Application Type</label>
                <select
                  value={appForm.application_type}
                  onChange={(e) => setAppForm({ ...appForm, application_type: e.target.value })}
                  className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-1.5 text-sm"
                >
                  <option value="provisional">Provisional</option>
                  <option value="pct">PCT International</option>
                  <option value="national_phase">PCT National/Regional Phase</option>
                  <option value="direct_non_provisional">Direct Non-Provisional</option>
                  <option value="continuation">Continuation</option>
                  <option value="divisional">Divisional</option>
                  <option value="cip">Continuation-in-Part</option>
                </select>
              </div>
            </div>
            <div>
              <label className="block text-xs font-medium text-slate-700">Application Number</label>
              <input
                type="text"
                value={appForm.application_number}
                onChange={(e) => setAppForm({ ...appForm, application_number: e.target.value })}
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-1.5 text-sm"
              />
            </div>
            <div className="grid grid-cols-2 gap-3">
              <div>
                <label className="block text-xs font-medium text-slate-700">Filing Date</label>
                <input
                  type="date"
                  value={appForm.filing_date}
                  onChange={(e) => setAppForm({ ...appForm, filing_date: e.target.value })}
                  className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-1.5 text-sm"
                />
              </div>
              <div>
                <label className="block text-xs font-medium text-slate-700">Priority Date</label>
                <input
                  type="date"
                  value={appForm.effective_priority_date}
                  onChange={(e) => setAppForm({ ...appForm, effective_priority_date: e.target.value })}
                  className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-1.5 text-sm"
                />
              </div>
            </div>
            <div className="flex justify-end gap-2 pt-2">
              <button type="button" onClick={() => setNewAppModal(false)} className="rounded-lg border px-3 py-1.5 text-xs">
                Cancel
              </button>
              <button type="submit" className="rounded-lg bg-teal-700 px-4 py-1.5 text-xs font-medium text-white">
                Add Application
              </button>
            </div>
          </form>
        </Modal>

        {/* Add Relationship Modal */}
        <Modal open={newRelModal} onClose={() => setNewRelModal(false)} title="Add Family Lineage Relationship">
          <form
            onSubmit={async (e) => {
              e.preventDefault();
              await api.createRelationship({
                parent_application_id: Number(relForm.parent_application_id),
                child_application_id: Number(relForm.child_application_id),
                relationship_type: relForm.relationship_type,
              });
              setNewRelModal(false);
              await loadLineage(family.id);
            }}
            className="space-y-3"
          >
            <div>
              <label className="block text-xs font-medium text-slate-700">Parent Application</label>
              <select
                value={relForm.parent_application_id}
                onChange={(e) => setRelForm({ ...relForm, parent_application_id: e.target.value })}
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-1.5 text-sm"
              >
                {nodes.map((n: any) => (
                  <option key={n.id} value={n.id}>
                    [{n.jurisdiction_code}] {n.application_number || `#${n.id}`}
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label className="block text-xs font-medium text-slate-700">Child Application</label>
              <select
                value={relForm.child_application_id}
                onChange={(e) => setRelForm({ ...relForm, child_application_id: e.target.value })}
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-1.5 text-sm"
              >
                {nodes.map((n: any) => (
                  <option key={n.id} value={n.id}>
                    [{n.jurisdiction_code}] {n.application_number || `#${n.id}`}
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label className="block text-xs font-medium text-slate-700">Relationship Type</label>
              <select
                value={relForm.relationship_type}
                onChange={(e) => setRelForm({ ...relForm, relationship_type: e.target.value })}
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-1.5 text-sm"
              >
                <option value="priority_claim">Priority Claim (supports multiple provisionals)</option>
                <option value="pct_national_phase">PCT National Phase Entry</option>
                <option value="continuation">Continuation</option>
                <option value="divisional">Divisional</option>
                <option value="cip">Continuation-in-Part</option>
                <option value="ep_validation">EPO Validation</option>
              </select>
            </div>
            <div className="flex justify-end gap-2 pt-2">
              <button type="button" onClick={() => setNewRelModal(false)} className="rounded-lg border px-3 py-1.5 text-xs">
                Cancel
              </button>
              <button type="submit" className="rounded-lg bg-teal-700 px-4 py-1.5 text-xs font-medium text-white">
                Link Applications
              </button>
            </div>
          </form>
        </Modal>

        {/* Edit Family Modal */}
        <Modal open={editFamModal} onClose={() => setEditFamModal(false)} title={`Edit Family ${family.internal_ref}`}>
          <form
            onSubmit={async (e) => {
              e.preventDefault();
              await api.updateFamily(family.id, {
                ...editFamForm,
                short_name: editFamForm.short_name || null,
                technology_area: editFamForm.technology_area || null,
                earliest_priority_date: editFamForm.earliest_priority_date || null,
                notes: editFamForm.notes || null,
              });
              setEditFamModal(false);
              await loadLineage(family.id);
              await loadFamilies();
            }}
            className="space-y-3"
          >
            <div>
              <label className="block text-xs font-medium text-slate-700">Invention Title</label>
              <input
                type="text"
                value={editFamForm.title}
                onChange={(e) => setEditFamForm({ ...editFamForm, title: e.target.value })}
                required
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-1.5 text-sm"
              />
            </div>
            <div className="grid grid-cols-2 gap-3">
              <div>
                <label className="block text-xs font-medium text-slate-700">Short Name</label>
                <input
                  type="text"
                  value={editFamForm.short_name}
                  onChange={(e) => setEditFamForm({ ...editFamForm, short_name: e.target.value })}
                  className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-1.5 text-sm"
                />
              </div>
              <div>
                <label className="block text-xs font-medium text-slate-700">Technology Area</label>
                <input
                  type="text"
                  value={editFamForm.technology_area}
                  onChange={(e) => setEditFamForm({ ...editFamForm, technology_area: e.target.value })}
                  className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-1.5 text-sm"
                />
              </div>
            </div>
            <div className="grid grid-cols-2 gap-3">
              <div>
                <label className="block text-xs font-medium text-slate-700">Earliest Priority Date</label>
                <input
                  type="date"
                  value={editFamForm.earliest_priority_date}
                  onChange={(e) => setEditFamForm({ ...editFamForm, earliest_priority_date: e.target.value })}
                  className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-1.5 text-sm"
                />
              </div>
              <div>
                <label className="block text-xs font-medium text-slate-700">Overall Status</label>
                <input
                  type="text"
                  value={editFamForm.overall_status}
                  onChange={(e) => setEditFamForm({ ...editFamForm, overall_status: e.target.value })}
                  className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-1.5 text-sm"
                />
              </div>
            </div>
            <div>
              <label className="block text-xs font-medium text-slate-700">Notes</label>
              <textarea
                rows={2}
                value={editFamForm.notes}
                onChange={(e) => setEditFamForm({ ...editFamForm, notes: e.target.value })}
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-1.5 text-sm"
              />
            </div>
            <div className="flex justify-end gap-2 pt-2">
              <button type="button" onClick={() => setEditFamModal(false)} className="rounded-lg border px-3 py-1.5 text-xs">
                Cancel
              </button>
              <button type="submit" className="rounded-lg bg-teal-700 px-4 py-1.5 text-xs font-medium text-white">
                Save Family Changes
              </button>
            </div>
          </form>
        </Modal>
      </div>
    );
  }

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-xl font-semibold text-slate-900">Patent Portfolio & Families</h1>
          <p className="text-sm text-slate-500">
            Manage international patent families, multi-priority lineages, and individual filings.
          </p>
        </div>
        <button
          onClick={() => setNewFamModal(true)}
          className="inline-flex items-center gap-1.5 rounded-lg bg-teal-700 px-3.5 py-2 text-xs font-medium text-white hover:bg-teal-800"
        >
          <Plus className="h-4 w-4" /> New Patent Family
        </button>
      </div>

      <div className="relative max-w-md">
        <Search className="absolute left-3 top-2.5 h-4 w-4 text-slate-400" />
        <input
          type="text"
          value={search}
          onChange={(e) => setSearch(e.target.value)}
          placeholder="Search families by ref (PF-001), title, or technology..."
          className="w-full rounded-lg border border-slate-300 bg-white py-2 pl-9 pr-3 text-sm focus:border-teal-600 focus:outline-none"
        />
      </div>

      <div className="grid grid-cols-1 gap-4">
        {families.map((fam) => (
          <div
            key={fam.id}
            onClick={() => onSelectFamily(fam.id)}
            className="cursor-pointer rounded-xl border border-slate-200 bg-white p-5 shadow-sm transition hover:border-teal-400"
          >
            <div className="flex flex-wrap items-start justify-between gap-3">
              <div>
                <div className="flex flex-wrap items-center gap-2">
                  <span className="rounded-md bg-teal-700 px-2 py-0.5 font-mono text-xs font-bold text-white">
                    {fam.internal_ref}
                  </span>
                  <h2 className="text-base font-semibold text-slate-900">{fam.title}</h2>
                </div>
                <div className="mt-1.5 flex flex-wrap items-center gap-3 text-xs text-slate-500">
                  <span>Area: {fam.technology_area || "Biotech"}</span>
                  <span>·</span>
                  <span>
                    Earliest Priority: <strong className="font-mono text-slate-700">{fam.earliest_priority_date || "—"}</strong>
                  </span>
                  <span>·</span>
                  <span>{fam.application_count} applications ({fam.granted_count} granted)</span>
                </div>
              </div>
              <div className="flex flex-wrap gap-1">
                {(fam.jurisdictions || []).map((j: string) => (
                  <span key={j} className="rounded bg-slate-100 px-2 py-0.5 text-[11px] font-semibold text-slate-700">
                    {j}
                  </span>
                ))}
              </div>
            </div>
          </div>
        ))}
      </div>

      <Modal open={newFamModal} onClose={() => setNewFamModal(false)} title="Create New Patent Family">
        <form
          onSubmit={async (e) => {
            e.preventDefault();
            await api.createFamily({
              ...famForm,
              earliest_priority_date: famForm.earliest_priority_date || null,
            });
            setNewFamModal(false);
            setFamForm({
              internal_ref: "",
              title: "",
              short_name: "",
              technology_area: "Enzyme Engineering",
              earliest_priority_date: "",
              confidentiality_level: "unpublished_secret",
            });
            await loadFamilies();
          }}
          className="space-y-3"
        >
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block text-xs font-medium text-slate-700">Internal Ref</label>
              <input
                type="text"
                value={famForm.internal_ref}
                onChange={(e) => setFamForm({ ...famForm, internal_ref: e.target.value })}
                placeholder="PF-004"
                required
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-1.5 text-sm"
              />
            </div>
            <div>
              <label className="block text-xs font-medium text-slate-700">Earliest Priority Date</label>
              <input
                type="date"
                value={famForm.earliest_priority_date}
                onChange={(e) => setFamForm({ ...famForm, earliest_priority_date: e.target.value })}
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-1.5 text-sm"
              />
            </div>
          </div>
          <div>
            <label className="block text-xs font-medium text-slate-700">Invention Title</label>
            <input
              type="text"
              value={famForm.title}
              onChange={(e) => setFamForm({ ...famForm, title: e.target.value })}
              required
              className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-1.5 text-sm"
            />
          </div>
          <div className="flex justify-end gap-2 pt-2">
            <button type="button" onClick={() => setNewFamModal(false)} className="rounded-lg border px-3 py-1.5 text-xs">
              Cancel
            </button>
            <button type="submit" className="rounded-lg bg-teal-700 px-4 py-1.5 text-xs font-medium text-white">
              Create Family
            </button>
          </div>
        </form>
      </Modal>
    </div>
  );
};
