/**
 * Normalizes and groups flat lifecycle/audit events by Request Thread (`request_id`)
 * and structures verification/repair cycles sequentially inside each request.
 */

export function normalizeLogRecord(raw) {
  if (!raw) return null;
  if (raw.event && raw.data !== undefined) return raw;
  let parsedData = {};
  let summary = raw.details || raw.summary || '';
  try {
    const obj = typeof raw.details === 'string' ? JSON.parse(raw.details) : (raw.details || {});
    if (obj && typeof obj === 'object') {
      summary = obj.summary || summary;
      parsedData = obj;
    }
  } catch (_) {}
  return {
    id: raw.id,
    event: raw.action || raw.event || 'INFO',
    status: raw.status || 'info',
    session_id: raw.session_id,
    timestamp: raw.created_at || raw.timestamp,
    summary,
    data: parsedData,
  };
}

function deriveGroupStatus(chronologicalItems) {
  if (!chronologicalItems.length) return 'in_progress';
  const last = chronologicalItems[chronologicalItems.length - 1];
  const hasSuccess = chronologicalItems.some(
    (e) => (e.event === 'TOOL_VERIFIED' || e.event === 'TOOL_REUSED') && e.status === 'success'
  );
  if (hasSuccess && last.status !== 'failed' && last.status !== 'security_violation') {
    return 'success';
  }
  if (last.event === 'TOOL_FAILED' || last.status === 'failed' || last.status === 'error') {
    return 'failed';
  }
  if (last.status === 'security_violation') {
    return 'security_violation';
  }
  return 'in_progress';
}

function buildPhases(chronologicalItems) {
  const initialSteps = [];
  const repairCycles = new Map();
  let currentRepairAttempt = 0;

  for (const item of chronologicalItems) {
    const ev = item.event;
    const explicitAttempt = Number(item.data?.attempt || 0);

    if (ev === 'REPAIR_ATTEMPT') {
      currentRepairAttempt = explicitAttempt || currentRepairAttempt + 1;
    }

    const belongsToRepair =
      currentRepairAttempt > 0 &&
      (ev === 'REPAIR_ATTEMPT' ||
        (explicitAttempt > 1) ||
        (ev === 'FORGE_STARTED' && explicitAttempt === currentRepairAttempt) ||
        (ev === 'AGENT_THINKING' && explicitAttempt === currentRepairAttempt) ||
        (ev === 'SANDBOX_TESTING' && explicitAttempt > 1) ||
        ((ev === 'TOOL_FAILED' || ev === 'TOOL_VERIFIED') && explicitAttempt > 1));

    if (belongsToRepair) {
      const cycleNum = explicitAttempt > 1 && ev !== 'REPAIR_ATTEMPT' && explicitAttempt > currentRepairAttempt
        ? explicitAttempt - 1
        : (ev === 'REPAIR_ATTEMPT' ? currentRepairAttempt : currentRepairAttempt);
      if (!repairCycles.has(cycleNum)) {
        repairCycles.set(cycleNum, { attempt: cycleNum, items: [] });
      }
      repairCycles.get(cycleNum).items.push(item);
    } else {
      initialSteps.push(item);
    }
  }

  return {
    initialSteps,
    repairCycles: Array.from(repairCycles.values()).sort((a, b) => a.attempt - b.attempt),
  };
}

export function groupEventsByRequest(rawItems) {
  const normalized = (rawItems || []).map(normalizeLogRecord).filter(Boolean);
  // Sort oldest-first to reconstruct chronological phases per request cleanly
  const chronological = [...normalized].sort((a, b) => {
    const ta = a.timestamp ? new Date(a.timestamp).getTime() : 0;
    const tb = b.timestamp ? new Date(b.timestamp).getTime() : 0;
    if (ta !== tb) return ta - tb;
    return (a.id || 0) - (b.id || 0);
  });

  const groupsMap = new Map();
  let syntheticSeq = 0;
  let currentLegacyKey = null;

  for (const item of chronological) {
    const reqId = item.data?.request_id;
    let groupKey = reqId;

    if (!groupKey) {
      const isNewThinking =
        item.event === 'AGENT_THINKING' &&
        (item.data?.task || (item.summary || '').toLowerCase().includes('analyzing task'));
      if (!currentLegacyKey || isNewThinking) {
        syntheticSeq += 1;
        currentLegacyKey = `legacy-${item.session_id || 'global'}-${syntheticSeq}`;
      }
      groupKey = currentLegacyKey;
    }

    if (!groupsMap.has(groupKey)) {
      groupsMap.set(groupKey, {
        requestId: groupKey,
        sessionId: item.session_id || '',
        prompt: item.data?.prompt_preview || item.data?.task || item.summary || 'Agent Request',
        startedAt: item.timestamp,
        updatedAt: item.timestamp,
        items: [],
      });
    }

    const g = groupsMap.get(groupKey);
    if (item.data?.prompt_preview && g.prompt === (g.items[0]?.summary || 'Agent Request')) {
      g.prompt = item.data.prompt_preview;
    } else if (item.data?.task && !item.data?.prompt_preview) {
      g.prompt = item.data.task;
    }
    g.updatedAt = item.timestamp || g.updatedAt;
    g.items.push(item);
  }

  const result = Array.from(groupsMap.values()).map((g) => {
    const status = deriveGroupStatus(g.items);
    const { initialSteps, repairCycles } = buildPhases(g.items);
    return {
      ...g,
      status,
      initialSteps,
      repairCycles,
      repairCount: repairCycles.length,
    };
  });

  // Newest request first
  return result.sort((a, b) => {
    const ta = a.updatedAt ? new Date(a.updatedAt).getTime() : 0;
    const tb = b.updatedAt ? new Date(b.updatedAt).getTime() : 0;
    return tb - ta;
  });
}
