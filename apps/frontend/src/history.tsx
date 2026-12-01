import { useEffect, useState, type ReactNode } from "react";
import { api, friendlyError } from "./api";
import type { DeploymentView, RemediationView } from "./main";

type CursorPage = { next_cursor: string | null };

function PagedList<T extends CursorPage>({ path, token, children }: {
  path: string;
  token: string;
  children: (page: T) => ReactNode;
}) {
  const [request, setRequest] = useState<{ cursor: string | null }>({ cursor: null });
  const [page, setPage] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    const controller = new AbortController();
    const separator = path.includes("?") ? "&" : "?";
    const url = request.cursor === null ? path : `${path}${separator}cursor=${encodeURIComponent(request.cursor)}`;
    api<T>(url, token, { signal: controller.signal })
      .then(result => { if (!controller.signal.aborted) setPage(result); })
      .catch(err => { if (!controller.signal.aborted) setError(friendlyError(err)); });
    return () => controller.abort();
  }, [path, token, request]);

  function load(cursor: string | null) {
    setPage(null);
    setError(null);
    setRequest({ cursor });
  }
  if (error) return <><p role="alert" className="alert">{error}</p><button onClick={() => load(request.cursor)}>다시 시도</button></>;
  if (!page) return <p role="status">불러오는 중…</p>;
  return <>
    {children(page)}
    <div className="row">
      {request.cursor !== null && <button className="ghost" onClick={() => load(null)}>첫 페이지</button>}
      {page.next_cursor !== null && <button onClick={() => load(page.next_cursor)}>다음 페이지</button>}
    </div>
  </>;
}

const AUDIT_EVENT_TYPES = [
  "DEPLOYMENT_REQUESTED", "DEPLOYMENT_APPROVED", "DEPLOYMENT_REJECTED",
  "POLICY_SOURCE_APPROVED", "POLICY_PROFILE_PUBLISHED", "POLICY_PROFILE_RETIRED",
  "REMEDIATION_DECIDED", "REMEDIATION_EXCEPTION_APPROVED", "APPLY_DISPATCHED",
  "APPLY_COMPLETED", "APPLY_FAILED", "POST_DEPLOY_VERIFIED", "MANUAL_RECONCILIATION_REQUIRED",
];

type AuditPage = CursorPage & { events: { event_id: string; event_type: string; occurred_at: string; details: Record<string, unknown> }[] };
const displayTime = (value: string) => new Date(value).toLocaleString("ko-KR", { hour12: false });

export function AuditPanel({ token }: { token: string }) {
  const [eventType, setEventType] = useState("");
  const path = eventType ? `/audit-events?event_type=${encodeURIComponent(eventType)}` : "/audit-events";
  return <div className="panel"><div className="card">
    <h2>감사 이력</h2>
    <label>이벤트 종류
      <select value={eventType} onChange={e => setEventType(e.target.value)}>
        <option value="">전체</option>
        {AUDIT_EVENT_TYPES.map(type => <option key={type}>{type}</option>)}
      </select>
    </label>
    <PagedList<AuditPage> key={path} path={path} token={token}>{page => page.events.length > 0
      ? <ul className="execution-list">{page.events.map(event => <li key={event.event_id}>
        <details>
          <summary><time dateTime={event.occurred_at}>{displayTime(event.occurred_at)}</time> · {event.event_type}</summary>
          <code>{event.event_id}</code>
          <pre className="history-details">{JSON.stringify(event.details, null, 2)}</pre>
        </details>
      </li>)}</ul>
      : <p>{page.next_cursor ? "이 페이지에는 일치하는 이벤트가 없습니다." : "표시할 감사 이벤트가 없습니다."}</p>}
    </PagedList>
  </div></div>;
}

type AssessmentSummary = {
  assessment_id: string;
  repository_id: string;
  policy_profile_id: string;
  phase: string | null;
  started_at?: string | null;
  evaluated_at?: string | null;
};
type RemediationSummary = { remediation_id: string; finding_id: string; status: string; decided_at: string | null };
type DeploymentSummary = { deployment_id: string; repository_id: string; created_at: string | null };
type HistoryPage<T> = CursorPage & { items: T[] };
type Detail = { kind: "remediation" | "deployment"; id: string };
type Coverage = { completed_evaluations: number; planned_evaluations: number };

type AssessmentComparison = {
  comparable: boolean;
  ineligibility_reasons: string[];
  source_coverage: Coverage;
  verification_coverage: Coverage;
  source_readiness_score: { score: number } | null;
  verification_readiness_score: { score: number } | null;
  readiness_score_delta: number | null;
  finding_resolutions: { resource_id: string; rule_id: string; rule_version: string; perspective: string; resolution: string }[];
};

function ReadDetails<T>({ path, token, unavailable, children }: {
  path: string;
  token: string;
  unavailable?: string;
  children: (value: T) => ReactNode;
}) {
  const [record, setRecord] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [retry, setRetry] = useState(0);
  useEffect(() => {
    const controller = new AbortController();
    api<T>(path, token, { signal: controller.signal })
      .then(value => { if (!controller.signal.aborted) setRecord(value); })
      .catch(err => {
        if (controller.signal.aborted) return;
        const message = friendlyError(err);
        setError(unavailable && /\b404\b/.test(message) ? unavailable : message);
      });
    return () => controller.abort();
  }, [path, token, unavailable, retry]);
  return <>
    {record ? children(record) : error ? <p role="alert" className="alert">{error}</p> : <p role="status">불러오는 중…</p>}
    {(record || error) && <button className="ghost" onClick={() => { setRecord(null); setError(null); setRetry(value => value + 1); }}>새로 고침</button>}
  </>;
}

function Comparison({ value }: { value: AssessmentComparison }) {
  const before = value.source_coverage;
  const after = value.verification_coverage;
  const score = (result: { score: number } | null) => result === null ? "미산출" : `${result.score.toFixed(2)}점`;
  return <>
    <dl className="history-facts">
      <dt>평가 완료</dt><dd>{before.completed_evaluations}/{before.planned_evaluations} → {after.completed_evaluations}/{after.planned_evaluations}</dd>
      <dt>준비도 점수</dt><dd>{score(value.source_readiness_score)} → {score(value.verification_readiness_score)}</dd>
      <dt>점수 변화</dt><dd>{value.readiness_score_delta !== null ? `${value.readiness_score_delta.toFixed(2)}점` : value.ineligibility_reasons.join(", ")}</dd>
    </dl>
    {value.finding_resolutions.length > 0 && <ul className="execution-list">{value.finding_resolutions.map(item =>
      <li key={JSON.stringify([item.resource_id, item.rule_id, item.rule_version, item.perspective])}>
        <strong>{item.resolution}</strong> · {item.rule_id}@{item.rule_version} · {item.perspective} · <code>{item.resource_id}</code>
      </li>)}</ul>}
  </>;
}

type RunObservability = {
  captured_at: string;
  meets_gate: boolean;
  sensitive_data_absent_verified: boolean;
} & Record<typeof METRICS[number][0], Record<string, unknown> & { meets_gate: boolean }>;

const METRICS = [
  ["assessment_success", "평가 실행"], ["bedrock_usage", "Bedrock 사용량"], ["queue_health", "큐 상태"],
  ["job_resumption", "작업 재개"], ["plan_apply", "Plan · Apply"], ["audit_trail", "감사 추적"], ["cost", "비용"],
] as const;

function Observability({ value }: { value: RunObservability }) {
  return <>
    <p><time dateTime={value.captured_at}>{displayTime(value.captured_at)}</time> · {value.meets_gate ? "게이트 충족" : "게이트 미충족"}</p>
    <p>민감 원문 부재 확인 {value.sensitive_data_absent_verified ? "완료" : "대기"}</p>
    {METRICS.map(([key, label]) => {
      const { meets_gate, ...metrics } = value[key];
      return <details key={key}>
        <summary>{label} · {meets_gate ? "충족" : "미충족"}</summary>
        <dl className="history-facts">
          {Object.entries(metrics).map(([name, metric]) => <div key={name}><dt>{name}</dt><dd>{JSON.stringify(metric)}</dd></div>)}
        </dl>
      </details>;
    })}
  </>;
}

function DeploymentDetails({ id, token, isAdmin, openAssessment }: { id: string; token: string; isAdmin: boolean; openAssessment: (id: string) => void }) {
  const [showMetrics, setShowMetrics] = useState(false);
  const path = `/deployments/${encodeURIComponent(id)}`;
  return <>
    <ReadDetails<DeploymentView> path={path} token={token}>{value => <>
      <p>상태 <strong>{value.status}</strong> · Commit <code>{value.commit_sha}</code></p>
      <button className="ghost" onClick={() => openAssessment(value.source_assessment_id)}>배포 전 평가 열기</button>
      {value.verification_assessment_id
        ? <button className="ghost" onClick={() => openAssessment(value.verification_assessment_id!)}>배포 후 평가 열기</button>
        : <p>배포 후 검증 평가가 아직 시작되지 않았습니다.</p>}
      {value.verification_assessment_id && <section>
        <h3>배포 후 검증 비교</h3>
        <ReadDetails<AssessmentComparison> path={`${path}/verification`} token={token} unavailable="검증 비교를 아직 조회할 수 없습니다.">
          {comparison => <Comparison value={comparison} />}
        </ReadDetails>
      </section>}
    </>}</ReadDetails>
    {isAdmin && <section>
      <h3>관측 · 비용</h3>
      {showMetrics ? <ReadDetails<RunObservability> path={`${path}/observability`} token={token} unavailable="이 배포의 관측·비용 데이터를 아직 조회할 수 없습니다.">
        {value => <Observability value={value} />}
      </ReadDetails> : <button onClick={() => setShowMetrics(true)}>관측 데이터 조회</button>}
    </section>}
  </>;
}

function RemediationDetails({ id, token }: { id: string; token: string }) {
  return <ReadDetails<RemediationView> path={`/remediations/${encodeURIComponent(id)}`} token={token}>{value => <>
    <p>{value.status} · {value.decision.action}</p>
    {value.decision.manual_review_code && <p>{value.decision.manual_review_code}</p>}
    {value.result?.patch && <ul>{value.result.patch.changed_paths.map(path => <li key={path}><code>{path}</code></li>)}</ul>}
    {value.result?.sync_target && <p>동기화 대상 <code>{value.result.sync_target.commit_sha}</code></p>}
    {value.pull_request && <p><a href={value.pull_request.url} target="_blank" rel="noreferrer">Pull request #{value.pull_request.number}</a></p>}
    {value.failure && <p role="alert" className="alert">{value.failure.code} · {value.failure.reason}</p>}
  </>}</ReadDetails>;
}

const HISTORY_PAGE_SIZE = 25;

async function fetchHistory<T>(path: string, token: string, signal: AbortSignal): Promise<T[]> {
  const items: T[] = [];
  const cursors = new Set<string>();
  let cursor: string | null = null;
  do {
    const query = new URLSearchParams({ limit: "100" });
    if (cursor) query.set("cursor", cursor);
    const page = await api<HistoryPage<T>>(`${path}?${query}`, token, { signal });
    items.push(...page.items);
    cursor = page.next_cursor;
    if (cursor) {
      if (cursors.has(cursor)) throw new Error("실행 이력을 모두 불러오지 못했습니다.");
      cursors.add(cursor);
    }
  } while (cursor);
  return items;
}

function HistoryList<T>({ path, token, id, label, timestamp, onSelect }: {
  path: string;
  token: string;
  id: (item: T) => string;
  label: (item: T) => ReactNode;
  timestamp: (item: T) => string | null | undefined;
  onSelect: (id: string) => void;
}) {
  const [items, setItems] = useState<T[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [retry, setRetry] = useState(0);
  const [pageIndex, setPageIndex] = useState(0);
  useEffect(() => {
    const controller = new AbortController();
    fetchHistory<T>(path, token, controller.signal)
      .then(result => { if (!controller.signal.aborted) setItems(result); })
      .catch(err => { if (!controller.signal.aborted) setError(friendlyError(err)); });
    return () => controller.abort();
  }, [path, token, retry]);

  if (error) return <>
    <p role="alert" className="alert">{error}</p>
    <button onClick={() => { setError(null); setRetry(value => value + 1); }}>다시 시도</button>
  </>;
  if (!items) return <p role="status">불러오는 중…</p>;
  if (!items.length) return <p>표시할 실행 기록이 없습니다.</p>;

  const sorted = items.map(item => ({ item, id: id(item), time: timestamp(item) }))
    .sort((a, b) => (Date.parse(b.time ?? "") || 0) - (Date.parse(a.time ?? "") || 0) || a.id.localeCompare(b.id));
  const pageCount = Math.ceil(sorted.length / HISTORY_PAGE_SIZE);
  const currentPage = Math.min(pageIndex, pageCount - 1);
  const start = currentPage * HISTORY_PAGE_SIZE;
  return <>
    <ul className="execution-list">{sorted.slice(start, start + HISTORY_PAGE_SIZE).map(row => <li key={row.id}>
      <button className="ghost history-record" onClick={() => onSelect(row.id)}>
        <code>{row.id}</code><span>{label(row.item)}</span>
        {row.time ? <time dateTime={row.time}>{displayTime(row.time)}</time> : <span>시간 기록 없음</span>}
      </button>
    </li>)}</ul>
    {pageCount > 1 && <nav className="row" aria-label="실행 이력 페이지">
      {Array.from({ length: pageCount }, (_, index) => <button
        key={index}
        className={index === currentPage ? undefined : "ghost"}
        aria-current={index === currentPage ? "page" : undefined}
        aria-label={`${index + 1} 페이지`}
        onClick={() => setPageIndex(index)}
      >{index + 1}</button>)}
    </nav>}
  </>;
}

export function HistoryPanel({ token, isAdmin, openAssessment }: { token: string; isAdmin: boolean; openAssessment: (id: string) => void }) {
  const [kind, setKind] = useState("assessments");
  const [detail, setDetail] = useState<Detail | null>(null);
  return <div className="panel">
    <div className="card">
      <h2>실행 이력</h2>
      <label>실행 종류
        <select value={kind} onChange={e => { setKind(e.target.value); setDetail(null); }}>
          <option value="assessments">평가</option>
          <option value="remediations">조치</option>
          <option value="deployments">배포</option>
        </select>
      </label>
      {kind === "assessments" && <HistoryList<AssessmentSummary> path="/assessments" token={token}
        id={item => item.assessment_id}
        label={item => `${item.repository_id} · ${item.policy_profile_id}${item.phase === "POST_DEPLOY_VERIFICATION" ? " · 배포 후 검증" : ""}`}
        timestamp={item => item.started_at ?? item.evaluated_at}
        onSelect={openAssessment} />}
      {kind === "remediations" && <HistoryList<RemediationSummary> path="/remediations" token={token}
        id={item => item.remediation_id} label={item => `${item.status} · ${item.finding_id}`}
        timestamp={item => item.decided_at} onSelect={id => setDetail({ kind: "remediation", id })} />}
      {kind === "deployments" && <HistoryList<DeploymentSummary> path="/deployments" token={token}
        id={item => item.deployment_id} label={item => item.repository_id}
        timestamp={item => item.created_at} onSelect={id => setDetail({ kind: "deployment", id })} />}
    </div>
    {detail && <div className="card" key={detail.id}>
      <h2>{detail.kind === "deployment" ? "배포 상세" : "조치 상세"}</h2>
      <p><code>{detail.id}</code></p>
      {detail.kind === "deployment"
        ? <DeploymentDetails id={detail.id} token={token} isAdmin={isAdmin} openAssessment={openAssessment} />
        : <RemediationDetails id={detail.id} token={token} />}
    </div>}
  </div>;
}
