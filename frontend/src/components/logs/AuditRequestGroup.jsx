import React, { useState } from 'react';

const STATUS_BADGES = {
  success: 'bg-emerald-500/10 text-emerald-400 border-emerald-500/20',
  failed: 'bg-error-container/15 text-error border-error/25',
  security_violation: 'bg-error-container/15 text-error border-error/25',
  in_progress: 'bg-amber-500/10 text-amber-400 border-amber-500/20',
};

const AuditSubStep = ({ item, onInspect }) => {
  const isErr = item.status === 'error' || item.status === 'failed' || item.status === 'security_violation';
  return (
    <div className="bg-surface-container/60 rounded-xl p-3 border border-outline-variant/15 flex flex-col sm:flex-row sm:items-center justify-between gap-2.5">
      <div className="min-w-0 space-y-1">
        <div className="flex flex-wrap items-center gap-2">
          <span
            className={`text-[10px] uppercase font-bold tracking-wider px-2 py-0.5 rounded-md border font-mono ${
              isErr ? 'text-error border-error/20 bg-error-container/10' : 'text-primary border-primary/20 bg-primary-container/10'
            }`}
          >
            {item.event}
          </span>
          <span className="font-mono text-[11px] text-on-surface-variant">
            {item.timestamp ? new Date(item.timestamp).toLocaleTimeString() : ''}
          </span>
        </div>
        <p className="text-xs text-on-surface leading-relaxed">{item.summary}</p>
        {item.data?.violations?.length > 0 && (
          <p className="text-[11px] font-mono text-error truncate">
            Gate: {item.data.violations.join('; ')}
          </p>
        )}
      </div>
      <button
        type="button"
        onClick={() =>
          onInspect({
            id: item.id,
            action: item.event,
            status: item.status,
            session_id: item.session_id,
            created_at: item.timestamp,
            details: JSON.stringify(item.data || { summary: item.summary }),
          })
        }
        className="px-3 py-1.5 rounded-lg bg-surface-container-high hover:bg-surface-container text-[11px] font-semibold text-primary border border-outline-variant/20 transition flex items-center space-x-1 shrink-0 self-end sm:self-center"
      >
        <span className="material-symbols-outlined text-[15px]">visibility</span>
        <span>Inspect Trace</span>
      </button>
    </div>
  );
};

const AuditRequestGroup = ({ group, defaultExpanded, onInspect }) => {
  const [open, setOpen] = useState(defaultExpanded);
  const statusCls = STATUS_BADGES[group.status] || STATUS_BADGES.in_progress;

  return (
    <div className="bg-surface-container-low rounded-2xl border border-outline-variant/20 shadow-sm overflow-hidden">
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        className="w-full p-4 sm:p-5 text-left flex items-start justify-between gap-4 hover:bg-surface-container/40 transition"
      >
        <div className="min-w-0 flex-1 space-y-1.5">
          <div className="flex flex-wrap items-center gap-2">
            <span className={`text-[10px] uppercase font-bold tracking-wider px-2.5 py-0.5 rounded-full border font-mono ${statusCls}`}>
              {group.status}
            </span>
            {group.repairCount > 0 && (
              <span className="text-[10px] font-mono px-2 py-0.5 rounded-full bg-amber-500/10 text-amber-400 border border-amber-500/20">
                {group.repairCount} repair {group.repairCount === 1 ? 'cycle' : 'cycles'}
              </span>
            )}
            <span className="text-[11px] font-mono text-on-surface-variant">
              {group.items.length} events • {group.startedAt ? new Date(group.startedAt).toLocaleString() : ''}
            </span>
          </div>
          <p className="text-sm font-semibold text-on-surface line-clamp-2">{group.prompt}</p>
          {group.sessionId && (
            <span className="inline-block font-mono text-[11px] text-outline">
              Session: {group.sessionId}
            </span>
          )}
        </div>
        <span className="material-symbols-outlined text-[20px] text-on-surface-variant shrink-0 mt-1">
          {open ? 'expand_less' : 'expand_more'}
        </span>
      </button>

      {open && (
        <div className="px-4 sm:px-5 pb-4 sm:pb-5 pt-2 border-t border-outline-variant/15 space-y-3">
          {group.initialSteps.map((item, idx) => (
            <AuditSubStep key={item.id || `${group.requestId}-i-${idx}`} item={item} onInspect={onInspect} />
          ))}

          {group.repairCycles.map((cycle) => (
            <div
              key={`${group.requestId}-rc-${cycle.attempt}`}
              className="pl-3.5 border-l-2 border-amber-500/50 space-y-2.5"
            >
              <div className="text-xs font-mono font-semibold text-amber-400">
                Repair Attempt #{cycle.attempt}
              </div>
              {cycle.items.map((item, idx) => (
                <AuditSubStep key={item.id || `${group.requestId}-r${cycle.attempt}-${idx}`} item={item} onInspect={onInspect} />
              ))}
            </div>
          ))}
        </div>
      )}
    </div>
  );
};

export default AuditRequestGroup;
