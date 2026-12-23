"use client";

import { useEffect, useRef, useState } from "react";
import {
  Check,
  ChevronDown,
  CircleDollarSign,
  ClipboardCheck,
  Copy,
  Mail,
  MapPin,
  Percent,
  Phone,
  Search,
  X,
} from "lucide-react";
import Link from "next/link";
import { useParams } from "next/navigation";

import { useToast } from "@/components/toast/ToastProvider";
import {
  BUSINESS_SOURCE_TYPE_LABELS,
  type BusinessSource,
  fetchBusinessSource,
} from "@/lib/business-data";
import {
  fetchPledges,
  getBusinessSourcePledgeSummary,
  type BusinessSourcePledgeSummary,
  type Pledge,
} from "@/lib/pledge-data";
import { userFacingError } from "@/lib/user-facing-error";
import { PLEDGE_LABELS } from "@/components/pledges/pledge-labels";

const moneyFormatter = new Intl.NumberFormat(undefined, {
  minimumFractionDigits: 2,
  maximumFractionDigits: 2,
});

function formatMoney(value: string) {
  return `${PLEDGE_LABELS.currency} ${moneyFormatter.format(Number(value))}`;
}

function formatInterestTerms(source: BusinessSource) {
  if (source.interest_percentage != null) {
    return `${source.interest_percentage}% · ${source.days ?? "—"} days`;
  }
  if (source.interest_amount != null) {
    return `${PLEDGE_LABELS.currency} ${source.interest_amount} · ${source.days ?? "—"} days`;
  }
  return "—";
}

function paidPercentage(paid: string | undefined, total: string | undefined) {
  const paidAmount = Number(paid);
  const totalAmount = Number(total);
  if (!Number.isFinite(paidAmount) || !Number.isFinite(totalAmount) || totalAmount <= 0) return 0;
  return Math.min(100, Math.max(0, (paidAmount / totalAmount) * 100));
}

type PledgeFilter = "all" | "active" | "settled";

export default function BusinessSourceDetailPage() {
  const params = useParams<{ id: string }>();
  const sourceId = Number(params.id);
  const [source, setSource] = useState<BusinessSource | null>(null);
  const [pledges, setPledges] = useState<Pledge[]>([]);
  const [openPledgeIds, setOpenPledgeIds] = useState<Set<number>>(() => new Set());
  const [pledgeFilter, setPledgeFilter] = useState<PledgeFilter>("all");
  const [pledgeSearch, setPledgeSearch] = useState("");
  const [copiedPledgeId, setCopiedPledgeId] = useState<number | null>(null);
  const [pledgeSummary, setPledgeSummary] = useState<BusinessSourcePledgeSummary | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const toast = useToast();
  const copyFeedbackTimer = useRef<number | null>(null);
  const activePledges = pledges.filter((pledge) => pledge.status === "ACTIVE");
  const settledPledges = pledges.filter((pledge) => pledge.status !== "ACTIVE");
  const statusFilteredPledges = pledgeFilter === "active"
    ? activePledges
    : pledgeFilter === "settled"
      ? settledPledges
      : pledges;
  const searchValue = pledgeSearch.trim().replace(/^#/, "").toLocaleLowerCase();
  const visiblePledges = statusFilteredPledges.filter((pledge) =>
    pledge.pledge_number.toLocaleLowerCase().includes(searchValue)
    || String(pledge.id).includes(searchValue)
  );
  const allVisiblePledgesExpanded = visiblePledges.length > 0
    && visiblePledges.every((pledge) => openPledgeIds.has(pledge.id));
  const totalSummary = pledgeSummary?.summary.total;
  const paidProgress = paidPercentage(totalSummary?.paid, totalSummary?.total);

  async function copyPledgeInfo(pledge: Pledge) {
    try {
      await navigator.clipboard.writeText(`Pledge ${pledge.id} · ${pledge.pledge_number}`);
    } catch (copyError) {
      toast.error(userFacingError(copyError, "Could not copy this pledge number and code."));
      return;
    }

    setCopiedPledgeId(pledge.id);
    if (copyFeedbackTimer.current !== null) {
      window.clearTimeout(copyFeedbackTimer.current);
    }
    copyFeedbackTimer.current = window.setTimeout(() => {
      setCopiedPledgeId(null);
      copyFeedbackTimer.current = null;
    }, 1800);
    toast.success("Pledge number and code copied.", { icon: ClipboardCheck });
  }

  useEffect(() => () => {
    if (copyFeedbackTimer.current !== null) {
      window.clearTimeout(copyFeedbackTimer.current);
    }
  }, []);

  useEffect(() => {
    let current = true;
    if (!Number.isInteger(sourceId) || sourceId < 1) {
      return () => { current = false; };
    }

    Promise.all([
      fetchBusinessSource(sourceId),
      fetchPledges({ business_source: String(sourceId) }),
      getBusinessSourcePledgeSummary(sourceId),
    ])
      .then(([sourceData, pledgeData, summaryData]) => {
        if (current) {
          setSource(sourceData);
          setPledges(pledgeData);
          setOpenPledgeIds(new Set());
          setPledgeFilter("all");
          setPledgeSummary(summaryData);
          setError("");
        }
      })
      .catch((requestError: unknown) => {
        if (current) {
          setError(userFacingError(requestError, "Could not load this business source."));
        }
      })
      .finally(() => {
        if (current) setLoading(false);
      });

    return () => { current = false; };
  }, [sourceId]);

  return (
    <>
      <Link href="/business-sources" className="back-link">
        <span aria-hidden="true">←</span> Business Sources
      </Link>
      {!Number.isInteger(sourceId) || sourceId < 1 ? (
        <p className="notice notice-error" role="alert">This business source could not be found.</p>
      ) : error ? (
        <p className="notice notice-error" role="alert">{error}</p>
      ) : loading ? (
        <p className="detail-loading">Loading business source...</p>
      ) : source && (
        <>
          <section className="source-mobile-overview" aria-label="Business source details">
            <div className="source-mobile-title">
              <h1>
                {source.name.charAt(0).toLocaleUpperCase() + source.name.slice(1)}
                <span
                  className={`source-status-dot ${source.status === "ACTIVE" ? "is-active" : "is-inactive"}`}
                  role="img"
                  aria-label={source.status}
                />
              </h1>
              <span className="source-mobile-terms">
                {source.interest_percentage != null
                  ? <Percent aria-hidden="true" />
                  : <CircleDollarSign aria-hidden="true" />}
                <strong>{formatInterestTerms(source)}</strong>
              </span>
            </div>
            {source.description && <p className="page-description">{source.description}</p>}
            <div className="source-mobile-contact">
              {source.phone && (
                <a href={`tel:${source.phone.replace(/[^\d+]/g, "")}`} aria-label={`Phone ${source.phone}`}>
                  <Phone aria-hidden="true" />
                  <span>{source.phone}</span>
                </a>
              )}
              {source.address && (
                <span className="source-mobile-address">
                  <MapPin aria-hidden="true" />
                  <span>{source.address}</span>
                </span>
              )}
              {source.email?.trim() && (
                <a href={`mailto:${source.email}`} aria-label={`Email ${source.email}`}>
                  <Mail aria-hidden="true" />
                  <span>{source.email}</span>
                </a>
              )}
            </div>
            {source.pan_vat_number && (
              <p className="source-mobile-panvat">
              <span>PAN/VAT</span> {source.pan_vat_number}
              </p>
            )}
          </section>

          <section className="detail-heading">
            <div>
              <p className="eyebrow">{BUSINESS_SOURCE_TYPE_LABELS[source.source_type]} SOURCE</p>
              <h1>{source.name}</h1>
              {source.description && <p className="page-description">{source.description}</p>}
            </div>
            <div className="detail-actions">
              <span className={`status-badge status-${source.status.toLowerCase()}`}>{source.status}</span>
            </div>
          </section>

          <section className="source-detail-panel" aria-labelledby="source-details-heading">
            <h2 id="source-details-heading">Source Details</h2>
            <dl className="source-detail-grid">
              <div><dt>Source Type</dt><dd>{BUSINESS_SOURCE_TYPE_LABELS[source.source_type]}</dd></div>
              <div><dt>Phone</dt><dd>{source.phone || "—"}</dd></div>
              <div><dt>Address</dt><dd>{source.address || "—"}</dd></div>
              <div><dt>Email</dt><dd>{source.email || "—"}</dd></div>
              {source.pan_vat_number && <div><dt>PAN/VAT Number</dt><dd>{source.pan_vat_number}</dd></div>}
              <div>
                <dt>Interest Terms</dt>
                <dd>{formatInterestTerms(source)}</dd>
              </div>
            </dl>
          </section>

          <section className="source-account-section source-desktop-account-section" aria-labelledby="source-pledges-heading">
            <div className="source-account-heading">
              <div>
                <p className="eyebrow">PLEDGES</p>
                <h2 id="source-pledges-heading">Pledge Totals</h2>
              </div>
            </div>

            <p className="page-description">
              {PLEDGE_LABELS.asOf} {pledgeSummary?.as_of ?? "—"}
            </p>
            <div className="data-table-wrap source-pledge-summary-wrap">
              <table className="data-table">
                <thead>
                  <tr>
                    <th scope="col"></th>
                    <th scope="col">{PLEDGE_LABELS.total}</th>
                    <th scope="col">{PLEDGE_LABELS.paid}</th>
                    <th scope="col">{PLEDGE_LABELS.due}</th>
                  </tr>
                </thead>
                <tbody>
                  {(["principal", "interest", "total"] as const).map((rowName) => {
                    const row = pledgeSummary?.summary[rowName];
                    const label = rowName === "principal"
                      ? PLEDGE_LABELS.principal
                      : rowName === "interest"
                        ? PLEDGE_LABELS.interest
                        : PLEDGE_LABELS.total;
                    return (
                      <tr key={rowName}>
                        <th scope="row">{label}</th>
                        <td>{row ? formatMoney(row.total) : "—"}</td>
                        <td>{row ? formatMoney(row.paid) : "—"}</td>
                        <td>{row ? formatMoney(row.due) : "—"}</td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>

            <h2>All Pledges</h2>
            <div className="data-table-wrap source-pledges-table-wrap">
              <table className="data-table source-account-table">
                <thead>
                  <tr>
                    <th scope="col">Pledge</th>
                    <th scope="col">Customer</th>
                    <th scope="col">Date</th>
                    <th scope="col">Duration</th>
                    <th scope="col">Principal Due</th>
                    <th scope="col">Interest Due</th>
                    <th scope="col">Total Due</th>
                    <th scope="col">Status</th>
                  </tr>
                </thead>
                <tbody>
                  {loading ? (
                    <tr><td colSpan={8} className="table-message">Loading pledges...</td></tr>
                  ) : pledges.length === 0 ? (
                    <tr><td colSpan={8} className="table-message">No pledges for this source.</td></tr>
                  ) : pledges.map((pledge) => (
                    <tr key={pledge.id}>
                      <td><Link className="source-name-link" href={`/pledges/${pledge.id}/form`}>{pledge.pledge_number}</Link></td>
                      <td>{pledge.customer_name}</td>
                      <td>{pledge.pledge_date}</td>
                      <td>{pledge.age.text}</td>
                      <td className="source-account-amount">{formatMoney(pledge.calculation.outstanding_principal)}</td>
                      <td className="source-account-amount">{formatMoney(pledge.calculation.unpaid_interest)}</td>
                      <td className="source-account-amount">{formatMoney(pledge.calculation.total_outstanding)}</td>
                      <td><span className={`status-badge status-${pledge.status.toLowerCase()}`}>{pledge.status_label}</span></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>

          <section className="source-mobile-pledges-section" aria-label="Pledges">
            <section className="source-mobile-totals-card" aria-labelledby="mobile-pledge-totals-heading">
              <div className="source-mobile-totals-header">
                <h2 id="mobile-pledge-totals-heading">Pledge Totals</h2>
                <span>{PLEDGE_LABELS.asOf} {pledgeSummary?.as_of ?? "—"}</span>
              </div>
              <div className="source-mobile-total-hero">
                <div className="source-mobile-total-due">
                  <span>TOTAL DUE</span>
                  <strong>{totalSummary ? formatMoney(totalSummary.due) : "—"}</strong>
                </div>
                <div className="source-mobile-total-paid">
                  <span>Paid <strong>{totalSummary ? formatMoney(totalSummary.paid) : "—"}</strong></span>
                  <small>of {totalSummary ? formatMoney(totalSummary.total) : "—"} total</small>
                </div>
              </div>
              <div
                className="source-mobile-progress"
                role="progressbar"
                aria-label="Pledge amount paid"
                aria-valuemin={0}
                aria-valuemax={100}
                aria-valuenow={Math.round(paidProgress)}
              >
                <span style={{ width: `${paidProgress}%` }} />
              </div>
              <div className="source-mobile-total-breakdown">
                {(["principal", "interest"] as const).map((rowName) => {
                  const row = pledgeSummary?.summary[rowName];
                  const label = rowName === "principal" ? PLEDGE_LABELS.principal : PLEDGE_LABELS.interest;
                  return (
                    <div key={rowName}>
                      <span>{label}</span>
                      <strong>{row ? formatMoney(row.total) : "—"}</strong>
                      <small>Paid {row ? formatMoney(row.paid) : "—"}</small>
                    </div>
                  );
                })}
              </div>
            </section>

            <div className="source-mobile-pledges-header">
              <div className="source-mobile-pledges-title">
                <h2>All Pledges</h2>
                <span className="source-mobile-pledges-count">{pledges.length}</span>
              </div>
              <button
                className="source-mobile-expand-all"
                type="button"
                disabled={visiblePledges.length === 0}
                onClick={() => setOpenPledgeIds(
                  allVisiblePledgesExpanded
                    ? new Set()
                    : new Set(visiblePledges.map((pledge) => pledge.id)),
                )}
              >
                {allVisiblePledgesExpanded ? "Minimize all" : "Expand all"}
              </button>
            </div>

            <div className="source-mobile-pledge-filters" role="group" aria-label="Filter pledges">
              {([
                { value: "all", label: "All", count: pledges.length },
                { value: "active", label: "Active", count: activePledges.length },
                { value: "settled", label: "Settled", count: settledPledges.length },
              ] as const).map((filter) => (
                <button
                  key={filter.value}
                  className="source-mobile-pledge-filter"
                  type="button"
                  aria-pressed={pledgeFilter === filter.value}
                  onClick={() => {
                    setPledgeFilter(filter.value);
                    setOpenPledgeIds(new Set());
                  }}
                >
                  {filter.label} ({filter.count})
                </button>
              ))}
            </div>

            <label className="source-mobile-pledge-search">
              <Search aria-hidden="true" />
              <input
                type="search"
                value={pledgeSearch}
                onChange={(event) => {
                  setPledgeSearch(event.target.value);
                  setOpenPledgeIds(new Set());
                }}
                placeholder="Search number or code"
                aria-label="Search pledge number or code"
              />
              {pledgeSearch && (
                <button
                  type="button"
                  aria-label="Clear pledge search"
                  onClick={() => {
                    setPledgeSearch("");
                    setOpenPledgeIds(new Set());
                  }}
                >
                  <X aria-hidden="true" />
                </button>
              )}
            </label>

            <ul
              className="source-mobile-pledge-list"
              aria-label={visiblePledges.length > 5
                ? "Pledge records. Scroll within this list to see more."
                : "Pledge records"}
              tabIndex={visiblePledges.length > 5 ? 0 : undefined}
            >
              {visiblePledges.length === 0 ? (
                <li className="source-mobile-pledge-empty">
                  {pledges.length === 0
                    ? "No pledges for this source."
                    : pledgeSearch.trim()
                      ? "No pledges match your search."
                      : `No ${pledgeFilter} pledges for this source.`}
                </li>
              ) : visiblePledges.map((pledge) => {
                const isExpanded = openPledgeIds.has(pledge.id);
                const isActive = pledge.status === "ACTIVE";
                const isCopied = copiedPledgeId === pledge.id;
                const secondaryText = isActive
                  ? `${pledge.pledge_date} · ${pledge.age.text}`
                  : pledge.status === "CLOSED"
                    ? "Settled"
                    : pledge.status_label;
                return (
                  <li key={pledge.id}>
                    <article className="source-mobile-pledge-card">
                      <button
                        className="source-mobile-pledge-trigger"
                        type="button"
                        aria-label={`${isExpanded ? "Minimize" : "Expand"} pledge ${pledge.pledge_number}`}
                        aria-expanded={isExpanded}
                        aria-controls={`source-mobile-pledge-details-${pledge.id}`}
                        onClick={() => setOpenPledgeIds(
                          openPledgeIds.has(pledge.id) ? new Set() : new Set([pledge.id]),
                        )}
                      >
                        <span className={`source-mobile-pledge-dot ${isActive ? "is-active" : "is-settled"}`} aria-hidden="true" />
                        <span className="source-mobile-pledge-identity">
                          <span className="source-mobile-pledge-code">{pledge.pledge_number}</span>
                          <span className="source-mobile-pledge-meta">{secondaryText}</span>
                        </span>
                        <span className="source-mobile-pledge-due">{formatMoney(pledge.calculation.total_outstanding)}</span>
                        <ChevronDown className="source-mobile-pledge-chevron" aria-hidden="true" />
                      </button>
                      <button
                        className="source-mobile-pledge-copy"
                        type="button"
                        aria-label={isCopied
                          ? `Pledge ${pledge.pledge_number} copied`
                          : `Copy pledge ${pledge.pledge_number} and record number ${pledge.id}`}
                        onClick={() => void copyPledgeInfo(pledge)}
                      >
                        <span className="source-mobile-pledge-code">{pledge.pledge_number}</span>
                        {isCopied ? <Check aria-hidden="true" /> : <Copy aria-hidden="true" />}
                      </button>
                      <div
                        className="source-mobile-pledge-details"
                        id={`source-mobile-pledge-details-${pledge.id}`}
                        hidden={!isExpanded}
                      >
                        <dl>
                          <div><dt>Principal Due</dt><dd>{formatMoney(pledge.calculation.outstanding_principal)}</dd></div>
                          <div><dt>Interest Due</dt><dd>{formatMoney(pledge.calculation.unpaid_interest)}</dd></div>
                          <div><dt>Total Due</dt><dd>{formatMoney(pledge.calculation.total_outstanding)}</dd></div>
                        </dl>
                        <Link className="source-mobile-pledge-link" href={`/pledges/${pledge.id}/form`}>
                          View details <span aria-hidden="true">→</span>
                        </Link>
                      </div>
                    </article>
                  </li>
                );
              })}
            </ul>
          </section>
        </>
      )}
    </>
  );
}
