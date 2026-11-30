import React, { useEffect, useState } from "react";
import { Building2, History, Mail, MapPin, Pencil, Phone, Plus, Scale, UserRound, Users } from "lucide-react";
import { api } from "../../api/client";
import { Modal } from "../../components/Modal";
import { AttorneyItem, LawFirmItem } from "../../types";

interface Props {
  onOpenApplication?: (appId: number) => void;
}

export const DirectoryPage: React.FC<Props> = ({ onOpenApplication }) => {
  const [tab, setTab] = useState<"firms" | "attorneys" | "people" | "entities">("firms");
  const [firms, setFirms] = useState<LawFirmItem[]>([]);
  const [attorneys, setAttorneys] = useState<AttorneyItem[]>([]);
  const [people, setPeople] = useState<any[]>([]);
  const [entities, setEntities] = useState<any[]>([]);
  const [modalOpen, setModalOpen] = useState(false);
  const [editingId, setEditingId] = useState<number | null>(null);
  const [showHistoricalReps, setShowHistoricalReps] = useState(true);

  const emptyFirm = {
    name: "",
    country: "USA",
    covered_jurisdictions: "USPTO,WIPO",
    default_currency: "USD",
    billing_terms: "Net 30",
    contact_email: "",
    contact_phone: "",
    address: "",
    website: "",
    notes: "",
  };
  const emptyAttorney = {
    law_firm_id: "",
    full_name: "",
    role: "partner",
    email: "",
    phone: "",
    specialty: "",
    is_active: true,
    notes: "",
  };
  const emptyPerson = {
    full_name: "",
    email: "",
    affiliation: "",
    country: "USA",
    notes: "",
  };
  const emptyEntity = {
    name: "",
    entity_type: "company",
    country: "USA",
    registration_number: "",
    notes: "",
  };

  const [firmForm, setFirmForm] = useState(emptyFirm);
  const [attForm, setAttForm] = useState(emptyAttorney);
  const [personForm, setPersonForm] = useState(emptyPerson);
  const [entityForm, setEntityForm] = useState(emptyEntity);

  const load = async () => {
    const [f, a, p, e] = await Promise.all([
      api.getLawFirms(),
      api.getAttorneys(),
      api.getPeople(),
      api.getLegalEntities(),
    ]);
    setFirms(f);
    setAttorneys(a);
    setPeople(p);
    setEntities(e);
  };

  useEffect(() => {
    load();
  }, []);

  const openAddModal = () => {
    setEditingId(null);
    setFirmForm(emptyFirm);
    setAttForm({
      ...emptyAttorney,
      law_firm_id: firms.length > 0 ? String(firms[0].id) : "",
    });
    setPersonForm(emptyPerson);
    setEntityForm(emptyEntity);
    setModalOpen(true);
  };

  const openEditFirm = (f: LawFirmItem) => {
    setTab("firms");
    setEditingId(f.id);
    setFirmForm({
      name: f.name,
      country: f.country || "",
      covered_jurisdictions: f.covered_jurisdictions || "",
      default_currency: f.default_currency || "USD",
      billing_terms: f.billing_terms || "",
      contact_email: f.contact_email || "",
      contact_phone: f.contact_phone || "",
      address: f.address || "",
      website: f.website || "",
      notes: f.notes || "",
    });
    setModalOpen(true);
  };

  const openEditAttorney = (a: AttorneyItem) => {
    setTab("attorneys");
    setEditingId(a.id);
    setAttForm({
      law_firm_id: String(a.law_firm_id),
      full_name: a.full_name,
      role: a.role || "partner",
      email: a.email || "",
      phone: a.phone || "",
      specialty: a.specialty || "",
      is_active: a.is_active,
      notes: a.notes || "",
    });
    setModalOpen(true);
  };

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-xl font-semibold text-slate-900">Counsel, Inventors &amp; Ownership Entities</h1>
          <p className="text-sm text-slate-500">
            Manage law firms, individual patent attorneys, contact details, covered jurisdictions, and historical matter representation.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-3">
          {(tab === "firms" || tab === "attorneys") && (
            <label className="inline-flex cursor-pointer items-center gap-1.5 text-xs font-medium text-slate-700">
              <input
                type="checkbox"
                checked={showHistoricalReps}
                onChange={(e) => setShowHistoricalReps(e.target.checked)}
              />
              <History className="h-3.5 w-3.5 text-slate-500" /> Show historical representation
            </label>
          )}
          <button
            onClick={openAddModal}
            className="inline-flex items-center gap-1.5 rounded-lg bg-teal-700 px-3.5 py-2 text-xs font-medium text-white hover:bg-teal-800"
          >
            <Plus className="h-4 w-4" /> Add{" "}
            {tab === "firms" ? "Law Firm" : tab === "attorneys" ? "Attorney" : tab === "people" ? "Inventor" : "Legal Entity"}
          </button>
        </div>
      </div>

      <div className="flex flex-wrap gap-1 border-b border-slate-200">
        {[
          { id: "firms", label: `Law Firms (${firms.length})`, icon: Building2 },
          { id: "attorneys", label: `Attorneys (${attorneys.length})`, icon: Scale },
          { id: "people", label: `Inventors (${people.length})`, icon: UserRound },
          { id: "entities", label: `Applicants & Owners (${entities.length})`, icon: Users },
        ].map((t) => (
          <button
            key={t.id}
            onClick={() => setTab(t.id as any)}
            className={`inline-flex items-center gap-1.5 border-b-2 px-4 py-2 text-xs font-semibold ${
              tab === t.id ? "border-teal-700 text-teal-800" : "border-transparent text-slate-500 hover:text-slate-800"
            }`}
          >
            <t.icon className="h-3.5 w-3.5" /> {t.label}
          </button>
        ))}
      </div>

      {tab === "firms" && (
        <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
          {firms.map((f) => {
            const activeReps = f.active_representations || [];
            const histReps = f.historical_representations || [];
            return (
              <div key={f.id} className="rounded-xl border border-slate-200 bg-white p-4 text-xs shadow-sm">
                <div className="flex items-start justify-between gap-2">
                  <div>
                    <div className="flex flex-wrap items-center gap-2">
                      <h3 className="text-sm font-semibold text-slate-900">{f.name}</h3>
                      <span className="rounded bg-slate-100 px-2 py-0.5 font-mono text-[11px] font-semibold text-slate-700">
                        {f.default_currency}
                      </span>
                      <span className="rounded bg-teal-50 px-2 py-0.5 text-[10px] font-semibold text-teal-800">
                        {f.attorney_count ?? 0} attorneys
                      </span>
                    </div>
                    <div className="mt-1 text-slate-600">
                      Country: <strong>{f.country || "—"}</strong> · Jurisdictions:{" "}
                      <strong>{f.covered_jurisdictions || "—"}</strong> · Terms: {f.billing_terms || "—"}
                    </div>
                  </div>
                  <button
                    onClick={() => openEditFirm(f)}
                    className="inline-flex items-center gap-1 rounded-lg border border-slate-300 bg-white px-2.5 py-1 text-[11px] font-medium text-slate-700 hover:bg-slate-50"
                  >
                    <Pencil className="h-3 w-3" /> Edit
                  </button>
                </div>

                <div className="mt-2.5 flex flex-wrap gap-x-4 gap-y-1 text-[11px] text-slate-600">
                  {f.contact_email && (
                    <span className="inline-flex items-center gap-1">
                      <Mail className="h-3 w-3 text-slate-400" /> {f.contact_email}
                    </span>
                  )}
                  {f.contact_phone && (
                    <span className="inline-flex items-center gap-1">
                      <Phone className="h-3 w-3 text-slate-400" /> {f.contact_phone}
                    </span>
                  )}
                  {f.address && (
                    <span className="inline-flex items-center gap-1">
                      <MapPin className="h-3 w-3 text-slate-400" /> {f.address}
                    </span>
                  )}
                </div>

                {f.notes && (
                  <div className="mt-2 rounded-lg bg-slate-50 px-2.5 py-1.5 text-[11px] text-slate-600">
                    {f.notes}
                  </div>
                )}

                {(activeReps.length > 0 || (showHistoricalReps && histReps.length > 0)) && (
                  <div className="mt-3 space-y-1.5 border-t border-slate-100 pt-2.5">
                    <div className="text-[11px] font-semibold text-slate-700">
                      Patent Representation ({activeReps.length} active
                      {histReps.length > 0 ? `, ${histReps.length} historical` : ""})
                    </div>
                    <div className="flex flex-wrap gap-1.5">
                      {activeReps.map((r) => (
                        <button
                          key={r.assignment_id}
                          type="button"
                          onClick={() => onOpenApplication && onOpenApplication(r.application_id)}
                          className="rounded-md bg-teal-50 px-2 py-0.5 text-[10px] font-medium text-teal-900 ring-1 ring-teal-200 hover:bg-teal-100"
                        >
                          {r.family_internal_ref} · [{r.jurisdiction_code}] {r.application_number || `#${r.application_id}`} · {r.attorney_name}
                        </button>
                      ))}
                      {showHistoricalReps &&
                        histReps.map((r) => (
                          <button
                            key={r.assignment_id}
                            type="button"
                            onClick={() => onOpenApplication && onOpenApplication(r.application_id)}
                            className="rounded-md bg-slate-100 px-2 py-0.5 text-[10px] text-slate-600 ring-1 ring-slate-200 hover:bg-slate-200"
                          >
                            Historical: {r.family_internal_ref} · [{r.jurisdiction_code}] {r.application_number || `#${r.application_id}`} ({r.effective_from || "—"} → {r.effective_to || "ended"})
                          </button>
                        ))}
                    </div>
                  </div>
                )}
              </div>
            );
          })}
        </div>
      )}

      {tab === "attorneys" && (
        <div className="space-y-3">
          {attorneys.map((a) => {
            const activeReps = a.active_representations || [];
            const histReps = a.historical_representations || [];
            return (
              <div key={a.id} className="rounded-xl border border-slate-200 bg-white p-4 text-xs shadow-sm">
                <div className="flex flex-wrap items-start justify-between gap-3">
                  <div>
                    <div className="flex flex-wrap items-center gap-2">
                      <h3 className="text-sm font-semibold text-slate-900">{a.full_name}</h3>
                      <span className="font-medium text-teal-800">{a.law_firm_name}</span>
                      <span className="rounded bg-slate-100 px-2 py-0.5 text-[10px] font-semibold capitalize text-slate-700">
                        {a.role.replace(/_/g, " ")}
                      </span>
                      <span
                        className={`rounded-full px-2 py-0.5 text-[10px] font-semibold ${
                          a.is_active ? "bg-emerald-50 text-emerald-700 ring-1 ring-emerald-200" : "bg-slate-200 text-slate-600"
                        }`}
                      >
                        {a.is_active ? "Active" : "Inactive"}
                      </span>
                    </div>
                    <div className="mt-1 flex flex-wrap gap-x-4 gap-y-1 text-[11px] text-slate-600">
                      {a.specialty && <span>Specialty: {a.specialty}</span>}
                      {a.email && <span className="font-mono">{a.email}</span>}
                      {a.phone && <span className="font-mono">{a.phone}</span>}
                    </div>
                    {a.notes && <div className="mt-1 text-[11px] text-slate-500">{a.notes}</div>}
                  </div>
                  <button
                    onClick={() => openEditAttorney(a)}
                    className="inline-flex items-center gap-1 rounded-lg border border-slate-300 bg-white px-2.5 py-1 text-[11px] font-medium text-slate-700 hover:bg-slate-50"
                  >
                    <Pencil className="h-3 w-3" /> Edit
                  </button>
                </div>

                {(activeReps.length > 0 || (showHistoricalReps && histReps.length > 0)) && (
                  <div className="mt-2.5 flex flex-wrap gap-1.5 border-t border-slate-100 pt-2">
                    {activeReps.map((r) => (
                      <button
                        key={r.assignment_id}
                        type="button"
                        onClick={() => onOpenApplication && onOpenApplication(r.application_id)}
                        className="rounded-md bg-teal-50 px-2 py-0.5 text-[10px] font-medium text-teal-900 ring-1 ring-teal-200 hover:bg-teal-100"
                      >
                        Active ({r.role.replace(/_/g, " ")}): {r.family_internal_ref} · [{r.jurisdiction_code}] {r.application_number || `#${r.application_id}`}
                      </button>
                    ))}
                    {showHistoricalReps &&
                      histReps.map((r) => (
                        <button
                          key={r.assignment_id}
                          type="button"
                          onClick={() => onOpenApplication && onOpenApplication(r.application_id)}
                          className="rounded-md bg-slate-100 px-2 py-0.5 text-[10px] text-slate-600 ring-1 ring-slate-200 hover:bg-slate-200"
                        >
                          Historical: {r.family_internal_ref} · [{r.jurisdiction_code}] {r.application_number || `#${r.application_id}`} ({r.effective_from || "—"} → {r.effective_to || "ended"})
                        </button>
                      ))}
                  </div>
                )}
              </div>
            );
          })}
        </div>
      )}

      {tab === "people" && (
        <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
          <table className="w-full text-left text-xs">
            <thead>
              <tr className="border-b border-slate-200 text-[11px] uppercase tracking-wider text-slate-500">
                <th className="py-2 pr-3">Full Name</th>
                <th className="py-2 pr-3">Affiliation</th>
                <th className="py-2 pr-3">Country</th>
                <th className="py-2 pr-3">Email</th>
                <th className="py-2 text-right">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {people.map((p) => (
                <tr key={p.id}>
                  <td className="py-2.5 pr-3 font-semibold text-slate-900">{p.full_name}</td>
                  <td className="py-2.5 pr-3 text-slate-600">{p.affiliation || "—"}</td>
                  <td className="py-2.5 pr-3 text-slate-600">{p.country || "—"}</td>
                  <td className="py-2.5 pr-3 font-mono text-slate-500">{p.email || "—"}</td>
                  <td className="py-2.5 text-right">
                    <button
                      onClick={() => {
                        setEditingId(p.id);
                        setPersonForm({
                          full_name: p.full_name,
                          email: p.email || "",
                          affiliation: p.affiliation || "",
                          country: p.country || "",
                          notes: p.notes || "",
                        });
                        setModalOpen(true);
                      }}
                      className="inline-flex items-center gap-1 rounded border border-slate-300 px-2 py-0.5 text-[11px] hover:bg-slate-50"
                    >
                      <Pencil className="h-3 w-3" /> Edit
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {tab === "entities" && (
        <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
          <table className="w-full text-left text-xs">
            <thead>
              <tr className="border-b border-slate-200 text-[11px] uppercase tracking-wider text-slate-500">
                <th className="py-2 pr-3">Entity Name</th>
                <th className="py-2 pr-3">Type</th>
                <th className="py-2 pr-3">Country</th>
                <th className="py-2 pr-3">Registration No.</th>
                <th className="py-2 text-right">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {entities.map((ent) => (
                <tr key={ent.id}>
                  <td className="py-2.5 pr-3 font-semibold text-slate-900">{ent.name}</td>
                  <td className="py-2.5 pr-3 capitalize text-slate-600">{ent.entity_type.replace(/_/g, " ")}</td>
                  <td className="py-2.5 pr-3 text-slate-600">{ent.country || "—"}</td>
                  <td className="py-2.5 pr-3 font-mono text-slate-500">{ent.registration_number || "—"}</td>
                  <td className="py-2.5 text-right">
                    <button
                      onClick={() => {
                        setEditingId(ent.id);
                        setEntityForm({
                          name: ent.name,
                          entity_type: ent.entity_type,
                          country: ent.country || "",
                          registration_number: ent.registration_number || "",
                          notes: ent.notes || "",
                        });
                        setModalOpen(true);
                      }}
                      className="inline-flex items-center gap-1 rounded border border-slate-300 px-2 py-0.5 text-[11px] hover:bg-slate-50"
                    >
                      <Pencil className="h-3 w-3" /> Edit
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      <Modal
        open={modalOpen}
        onClose={() => setModalOpen(false)}
        title={`${editingId ? "Edit" : "Add"} ${
          tab === "firms" ? "Law Firm" : tab === "attorneys" ? "Attorney" : tab === "people" ? "Inventor" : "Legal Entity"
        }`}
      >
        {tab === "firms" && (
          <form
            onSubmit={async (e) => {
              e.preventDefault();
              if (editingId) await api.updateLawFirm(editingId, firmForm);
              else await api.createLawFirm(firmForm);
              setModalOpen(false);
              await load();
            }}
            className="space-y-3"
          >
            <div>
              <label className="block text-xs font-medium text-slate-700">Law Firm Name</label>
              <input
                type="text"
                value={firmForm.name}
                onChange={(e) => setFirmForm({ ...firmForm, name: e.target.value })}
                required
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-1.5 text-sm"
              />
            </div>
            <div className="grid grid-cols-2 gap-3">
              <div>
                <label className="block text-xs font-medium text-slate-700">Country</label>
                <input
                  type="text"
                  value={firmForm.country}
                  onChange={(e) => setFirmForm({ ...firmForm, country: e.target.value })}
                  className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-1.5 text-sm"
                />
              </div>
              <div>
                <label className="block text-xs font-medium text-slate-700">Covered Jurisdictions</label>
                <input
                  type="text"
                  placeholder="USPTO,EPO,WIPO"
                  value={firmForm.covered_jurisdictions}
                  onChange={(e) => setFirmForm({ ...firmForm, covered_jurisdictions: e.target.value })}
                  className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-1.5 text-sm"
                />
              </div>
              <div>
                <label className="block text-xs font-medium text-slate-700">Default Billing Currency</label>
                <input
                  type="text"
                  value={firmForm.default_currency}
                  onChange={(e) => setFirmForm({ ...firmForm, default_currency: e.target.value })}
                  className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-1.5 text-sm"
                />
              </div>
              <div>
                <label className="block text-xs font-medium text-slate-700">Billing Terms</label>
                <input
                  type="text"
                  value={firmForm.billing_terms}
                  onChange={(e) => setFirmForm({ ...firmForm, billing_terms: e.target.value })}
                  className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-1.5 text-sm"
                />
              </div>
              <div>
                <label className="block text-xs font-medium text-slate-700">Contact Email</label>
                <input
                  type="email"
                  value={firmForm.contact_email}
                  onChange={(e) => setFirmForm({ ...firmForm, contact_email: e.target.value })}
                  className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-1.5 text-sm"
                />
              </div>
              <div>
                <label className="block text-xs font-medium text-slate-700">Contact Phone</label>
                <input
                  type="text"
                  value={firmForm.contact_phone}
                  onChange={(e) => setFirmForm({ ...firmForm, contact_phone: e.target.value })}
                  className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-1.5 text-sm"
                />
              </div>
            </div>
            <div>
              <label className="block text-xs font-medium text-slate-700">Office Address</label>
              <input
                type="text"
                value={firmForm.address}
                onChange={(e) => setFirmForm({ ...firmForm, address: e.target.value })}
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-1.5 text-sm"
              />
            </div>
            <div>
              <label className="block text-xs font-medium text-slate-700">Notes</label>
              <textarea
                rows={2}
                value={firmForm.notes}
                onChange={(e) => setFirmForm({ ...firmForm, notes: e.target.value })}
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-1.5 text-sm"
              />
            </div>
            <div className="flex justify-end gap-2 pt-1">
              <button type="button" onClick={() => setModalOpen(false)} className="rounded-lg border px-3 py-1.5 text-xs">
                Cancel
              </button>
              <button type="submit" className="rounded-lg bg-teal-700 px-4 py-1.5 text-xs font-medium text-white">
                {editingId ? "Update Law Firm" : "Save Law Firm"}
              </button>
            </div>
          </form>
        )}

        {tab === "attorneys" && (
          <form
            onSubmit={async (e) => {
              e.preventDefault();
              const payload = { ...attForm, law_firm_id: Number(attForm.law_firm_id) };
              if (editingId) await api.updateAttorney(editingId, payload);
              else await api.createAttorney(payload);
              setModalOpen(false);
              await load();
            }}
            className="space-y-3"
          >
            <div>
              <label className="block text-xs font-medium text-slate-700">Law Firm</label>
              <select
                value={attForm.law_firm_id}
                onChange={(e) => setAttForm({ ...attForm, law_firm_id: e.target.value })}
                required
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-1.5 text-sm"
              >
                {firms.map((f) => (
                  <option key={f.id} value={f.id}>
                    {f.name}
                  </option>
                ))}
              </select>
            </div>
            <div className="grid grid-cols-2 gap-3">
              <div>
                <label className="block text-xs font-medium text-slate-700">Full Name</label>
                <input
                  type="text"
                  value={attForm.full_name}
                  onChange={(e) => setAttForm({ ...attForm, full_name: e.target.value })}
                  required
                  className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-1.5 text-sm"
                />
              </div>
              <div>
                <label className="block text-xs font-medium text-slate-700">Role / Title</label>
                <input
                  type="text"
                  value={attForm.role}
                  onChange={(e) => setAttForm({ ...attForm, role: e.target.value })}
                  className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-1.5 text-sm"
                />
              </div>
              <div>
                <label className="block text-xs font-medium text-slate-700">Email</label>
                <input
                  type="email"
                  value={attForm.email}
                  onChange={(e) => setAttForm({ ...attForm, email: e.target.value })}
                  className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-1.5 text-sm"
                />
              </div>
              <div>
                <label className="block text-xs font-medium text-slate-700">Phone</label>
                <input
                  type="text"
                  value={attForm.phone}
                  onChange={(e) => setAttForm({ ...attForm, phone: e.target.value })}
                  className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-1.5 text-sm"
                />
              </div>
            </div>
            <div>
              <label className="block text-xs font-medium text-slate-700">Specialty / Technical Area</label>
              <input
                type="text"
                value={attForm.specialty}
                onChange={(e) => setAttForm({ ...attForm, specialty: e.target.value })}
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-1.5 text-sm"
              />
            </div>
            <div>
              <label className="block text-xs font-medium text-slate-700">Notes</label>
              <textarea
                rows={2}
                value={attForm.notes}
                onChange={(e) => setAttForm({ ...attForm, notes: e.target.value })}
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-1.5 text-sm"
              />
            </div>
            <label className="inline-flex cursor-pointer items-center gap-2 text-xs text-slate-700">
              <input
                type="checkbox"
                checked={attForm.is_active}
                onChange={(e) => setAttForm({ ...attForm, is_active: e.target.checked })}
              />
              Attorney currently active
            </label>
            <div className="flex justify-end gap-2 pt-1">
              <button type="button" onClick={() => setModalOpen(false)} className="rounded-lg border px-3 py-1.5 text-xs">
                Cancel
              </button>
              <button type="submit" className="rounded-lg bg-teal-700 px-4 py-1.5 text-xs font-medium text-white">
                {editingId ? "Update Attorney" : "Save Attorney"}
              </button>
            </div>
          </form>
        )}

        {tab === "people" && (
          <form
            onSubmit={async (e) => {
              e.preventDefault();
              if (editingId) await api.updatePerson(editingId, personForm);
              else await api.createPerson(personForm);
              setModalOpen(false);
              await load();
            }}
            className="space-y-3"
          >
            <input
              type="text"
              placeholder="Inventor Full Name"
              value={personForm.full_name}
              onChange={(e) => setPersonForm({ ...personForm, full_name: e.target.value })}
              required
              className="w-full rounded-lg border border-slate-300 px-3 py-1.5 text-sm"
            />
            <input
              type="text"
              placeholder="Affiliation"
              value={personForm.affiliation}
              onChange={(e) => setPersonForm({ ...personForm, affiliation: e.target.value })}
              className="w-full rounded-lg border border-slate-300 px-3 py-1.5 text-sm"
            />
            <div className="grid grid-cols-2 gap-3">
              <input
                type="email"
                placeholder="Email"
                value={personForm.email}
                onChange={(e) => setPersonForm({ ...personForm, email: e.target.value })}
                className="rounded-lg border border-slate-300 px-3 py-1.5 text-sm"
              />
              <input
                type="text"
                placeholder="Country"
                value={personForm.country}
                onChange={(e) => setPersonForm({ ...personForm, country: e.target.value })}
                className="rounded-lg border border-slate-300 px-3 py-1.5 text-sm"
              />
            </div>
            <button type="submit" className="rounded-lg bg-teal-700 px-4 py-1.5 text-xs font-medium text-white">
              {editingId ? "Update Inventor" : "Save Inventor"}
            </button>
          </form>
        )}

        {tab === "entities" && (
          <form
            onSubmit={async (e) => {
              e.preventDefault();
              if (editingId) await api.updateLegalEntity(editingId, entityForm);
              else await api.createLegalEntity(entityForm);
              setModalOpen(false);
              await load();
            }}
            className="space-y-3"
          >
            <input
              type="text"
              placeholder="Legal Entity Name"
              value={entityForm.name}
              onChange={(e) => setEntityForm({ ...entityForm, name: e.target.value })}
              required
              className="w-full rounded-lg border border-slate-300 px-3 py-1.5 text-sm"
            />
            <select
              value={entityForm.entity_type}
              onChange={(e) => setEntityForm({ ...entityForm, entity_type: e.target.value })}
              className="w-full rounded-lg border border-slate-300 px-3 py-1.5 text-sm"
            >
              <option value="company">Company</option>
              <option value="university">University</option>
              <option value="research_institute">Research Institute</option>
              <option value="individual">Individual</option>
            </select>
            <div className="grid grid-cols-2 gap-3">
              <input
                type="text"
                placeholder="Country"
                value={entityForm.country}
                onChange={(e) => setEntityForm({ ...entityForm, country: e.target.value })}
                className="rounded-lg border border-slate-300 px-3 py-1.5 text-sm"
              />
              <input
                type="text"
                placeholder="Registration Number"
                value={entityForm.registration_number}
                onChange={(e) => setEntityForm({ ...entityForm, registration_number: e.target.value })}
                className="rounded-lg border border-slate-300 px-3 py-1.5 text-sm"
              />
            </div>
            <button type="submit" className="rounded-lg bg-teal-700 px-4 py-1.5 text-xs font-medium text-white">
              {editingId ? "Update Legal Entity" : "Save Legal Entity"}
            </button>
          </form>
        )}
      </Modal>
    </div>
  );
};
