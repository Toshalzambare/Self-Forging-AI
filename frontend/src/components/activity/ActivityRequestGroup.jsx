import React, { useState } from 'react';

const STATUS_BADGE = {
  success: { label: 'Succeeded', cls: 'bg-emerald-500/10 text-emerald-400 border-emerald-500/30', icon: 'check_circle' },
  failed: { label: 'Failed', cls: 'bg-rose-500/10 text-rose-400 border-rose-500/30', icon: 'cancel' },
  security_violation: { label: 'Gate Rejected', cls: 'bg-rose-500/10 text-rose-400 border-rose-500/30', icon: 'security' },
  in_progress: { label: 'Running', cls: 'bg-amber-500/10 text-amber-400 border-amber-500/30', icon: 'sync' },
};

const StepRow = ({ item, eventConfig, expandedTraceId, onToggleTrace, rowKey }) => {
  const cfg = eventConfig[item.event] || { label: item.event, color: 'text-slate-200 bg-slate-900 border-slate-800', icon: 'info' };
  const isExpanded = expandedTraceId === rowKey;
  const hasData = item.data && Object.keys(item.data).length > 0;
  const isErr = item.status === 'failed' || item.status === 'error' || item.status === 'security_violation';

  return (
    <div className={`p-2.5 rounded-lg border text-xs space-y-1.5 ${isErr ? 'bg-rose-950/20 border-rose-500/25' : 'bg-slate-900/70 border-slate-800/90'}`}>
      <div className="flex items-center justify-between gap-2">
        <span className={`px-1.5 py-0.5 rounded font-semibold text-[10px] tracking-wider uppercase border flex items-center space-x-1 ${cfg.color}`}>
          <span className="material-symbols-outlined text-[12px]">{cfg.icon}</span>
          <span>{cfg.label}</span>
        </span>
        <div className="flex items-center gap-2">
          <span className="text-[10px] font-mono text-slate-500">
            {item.timestamp ? new Date(item.timestamp).toLocaleTimeString() : ''}
          </span>
          {hasData && (
            <button
              type="button"
              onClick={() => onToggleTrace(isExpanded ? null : rowKey)}
              className="text-[10px] text-slate-400 hover:text-slate-200 font-medium flex items-center"
            >
              <span>{isExpanded ? 'Hide' : 'Details'}</span>
              <span className="material-symbols-outlined text-[13px]">{isExpanded ? 'expand_less' : 'expand_more'}</span>
            </button>
          )}
        </div>
      </div>

      <p className="text-slate-200 leading-relaxed">{item.summary}</p>

      {item.data?.violations?.length > 0 && (
        <ul className="text-[11px] font-mono text-rose-300 bg-rose-950/40 p-2 rounded border border-rose-500/20 list-disc list-inside space-y-0.5">
          {item.data.violations.map((v, i) => <li key={i}>{v}</li>)}
        </ul>
      )}

      {item.data?.research_context && (
        <div className="text-[11px] text-sky-300 bg-sky-950/30 p-2 rounded border border-sky-500/20 whitespace-pre-wrap max-h-28 overflow-y-auto">
          {item.data.research_context}
        </div>
      )}

      {isExpanded && hasData && (
        <pre className="p-2 rounded bg-slate-950 text-[10px] font-mono text-slate-300 overflow-x-auto max-h-40 border border-slate-800 whitespace-pre-wrap">
          {JSON.stringify(item.data, null, 2)}
        </pre>
      )}
    </div>
  );
};

const ActivityRequestGroup = ({ group, eventConfig, defaultExpanded, expandedTraceId, onToggleTrace }) => {
  const [open, setOpen] = useState(defaultExpanded);
  const badge = STATUS_BADGE[group.status] || STATUS_BADGE.in_progress;

  return (
    <div className="rounded-xl border border-slate-800 bg-slate-900/40 overflow-hidden shadow-sm">
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        className="w-full p-3.5 text-left flex items-start justify-between gap-3 hover:bg-slate-900/70 transition"
      >
        <div className="min-w-0 flex-1 space-y-1">
          <div className="flex flex-wrap items-center gap-1.5">
            <span className={`px-2 py-0.5 rounded-full text-[10px] font-semibold uppercase tracking-wider border inline-flex items-center gap-1 ${badge.cls}`}>
              <span className={`material-symbols-outlined text-[12px] ${group.status === 'in_progress' ? 'animate-spin' : ''}`}>
                {badge.icon}
              </span>
              <span>{badge.label}</span>
            </span>
            {group.repairCount > 0 && (
              <span className="px-2 py-0.5 rounded-full text-[10px] font-mono bg-orange-500/10 text-orange-300 border border-orange-500/20">
                {group.repairCount} {group.repairCount === 1 ? 'repair' : 'repairs'}
              </span>
            )}
            <span className="text-[10px] font-mono text-slate-500">
              {group.items.length} steps
            </span>
          </div>
          <p className="text-xs font-medium text-slate-100 line-clamp-2 leading-snug">
            {group.prompt}
          </p>
        </div>
        <span className="material-symbols-outlined text-[18px] text-slate-400 shrink-0 mt-0.5">
          {open ? 'expand_less' : 'expand_more'}
        </span>
      </button>

      {open && (
        <div className="px-3.5 pb-3.5 pt-1 space-y-2.5 border-t border-slate-800/70">
          {group.initialSteps.map((item, idx) => (
            <StepRow
              key={item.id || `${group.requestId}-init-${idx}`}
              item={item}
              eventConfig={eventConfig}
              expandedTraceId={expandedTraceId}
              onToggleTrace={onToggleTrace}
              rowKey={item.id || `${group.requestId}-init-${idx}`}
            />
          ))}

          {group.repairCycles.map((cycle) => {
            const passed = cycle.items.some((i) => i.event === 'TOOL_VERIFIED' && i.status === 'success');
            return (
              <div
                key={`${group.requestId}-repair-${cycle.attempt}`}
                className={`pl-3 border-l-2 space-y-2 ${passed ? 'border-emerald-500/60' : 'border-orange-500/60'}`}
              >
                <div className="flex items-center justify-between text-[11px] font-mono">
                  <span className={passed ? 'text-emerald-400 font-semibold' : 'text-orange-300 font-semibold'}>
                    Repair Attempt #{cycle.attempt}
                  </span>
                  <span className="text-slate-500">{passed ? 'Resolved' : 'Retrying / Unresolved'}</span>
                </div>
                {cycle.items.map((item, idx) => (
                  <StepRow
                    key={item.id || `${group.requestId}-r${cycle.attempt}-${idx}`}
                    item={item}
                    eventConfig={eventConfig}
                    expandedTraceId={expandedTraceId}
                    onToggleTrace={onToggleTrace}
                    rowKey={item.id || `${group.requestId}-r${cycle.attempt}-${idx}`}
                  />
                ))}
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
};

export default ActivityRequestGroup;
