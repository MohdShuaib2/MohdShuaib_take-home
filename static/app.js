(function () {
  "use strict";

  const state = {
    service: "",
    startDate: "",
    endDate: "",
    search: "",
    sortKey: "errors",
    sortDir: "desc",
    data: null,
    datasetRange: null,
    initialized: false,
    activeController: null,
  };

  const elements = {
    datasetRangeBadge: document.getElementById("dataset-range-badge"),
    headerScopeBadge: document.getElementById("header-scope-badge"),
    serviceFilter: document.getElementById("service-filter"),
    startDate: document.getElementById("start-date"),
    endDate: document.getElementById("end-date"),
    serviceSearch: document.getElementById("service-search"),
    resetFilters: document.getElementById("reset-filters"),
    statusBanner: document.getElementById("status-banner"),
    statusBannerTitle: document.getElementById("status-banner-title"),
    statusBannerMessage: document.getElementById("status-banner-message"),
    retryBtn: document.getElementById("retry-btn"),
    loadingOverlay: document.getElementById("loading-overlay"),
    kpiRequests: document.getElementById("kpi-requests"),
    kpiRequestsMeta: document.getElementById("kpi-requests-meta"),
    kpiErrorRate: document.getElementById("kpi-error-rate"),
    kpiErrorRateMeta: document.getElementById("kpi-error-rate-meta"),
    kpiSpend: document.getElementById("kpi-spend"),
    kpiSpendMeta: document.getElementById("kpi-spend-meta"),
    emptyState: document.getElementById("empty-state"),
    emptyStateMessage: document.getElementById("empty-state-message"),
    emptyResetBtn: document.getElementById("empty-reset-btn"),
    insightPanel: document.getElementById("insight-panel"),
    insightHeading: document.getElementById("insight-heading"),
    insightBadge: document.getElementById("insight-badge"),
    insightFocusBtn: document.getElementById("insight-focus-btn"),
    insightSummary: document.getElementById("insight-summary"),
    insightMetrics: document.getElementById("insight-metrics"),
    insightRecommendation: document.getElementById("insight-recommendation"),
    insightDisclosures: document.getElementById("insight-disclosures"),
    chartSection: document.getElementById("chart-section"),
    chartSubtitle: document.getElementById("chart-subtitle"),
    legendWindow: document.getElementById("legend-window"),
    chartWrapper: document.getElementById("chart-wrapper"),
    trendChart: document.getElementById("trend-chart"),
    chartTooltip: document.getElementById("chart-tooltip"),
    chartNote: document.getElementById("chart-note"),
    tableSection: document.getElementById("table-section"),
    tableCount: document.getElementById("table-count"),
    servicesTbody: document.getElementById("services-tbody"),
    qualityBadge: document.getElementById("quality-badge"),
    qualitySummaryMeta: document.getElementById("quality-summary-meta"),
    reconciliationGrid: document.getElementById("reconciliation-grid"),
    issuesList: document.getElementById("issues-list"),
  };

  const intFmt = new Intl.NumberFormat("en-US");
  const usdFmt = new Intl.NumberFormat("en-US", {
    style: "currency",
    currency: "USD",
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  });

  function formatInt(val) {
    return val === null || val === undefined ? "—" : intFmt.format(val);
  }

  function formatPct(val, digits) {
    if (val === null || val === undefined || Number.isNaN(val)) return "—";
    return Number(val).toFixed(digits === undefined ? 2 : digits) + "%";
  }

  function formatCurrency(val) {
    return val === null || val === undefined ? "—" : usdFmt.format(val);
  }

  function formatLatency(val) {
    return val === null || val === undefined ? "—" : intFmt.format(val) + " ms";
  }

  function formatShortDate(iso) {
    if (!iso) return "";
    const parts = iso.split("-");
    if (parts.length !== 3) return iso;
    const months = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
    const mIdx = parseInt(parts[1], 10) - 1;
    const day = parseInt(parts[2], 10);
    return (months[mIdx] || parts[1]) + " " + day;
  }

  function escapeHtml(text) {
    return String(text)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function humanizeIssueType(type) {
    const labels = {
      service_normalization: "Normalization",
      exact_duplicate: "Duplicate removed",
      conflicting_observation: "Conflict retained",
      missing_observation: "Missing day",
      missing_latency: "Null latency",
      negative_cost: "Negative cost",
      invalid_numeric: "Invalid number",
      invalid_record: "Invalid record",
    };
    return labels[type] || type;
  }

  function statusLabel(status) {
    const map = {
      critical: "Critical",
      warning: "Warning",
      healthy: "Healthy",
      insufficient_data: "Insufficient data",
    };
    return map[status] || "Unknown";
  }

  function statusClass(status) {
    const map = {
      critical: "status-critical",
      warning: "status-warning",
      healthy: "status-healthy",
    };
    return map[status] || "status-neutral";
  }

  function setLoading(isLoading) {
    elements.loadingOverlay.classList.toggle("hidden", !isLoading);
  }

  function showError(title, message) {
    elements.statusBannerTitle.textContent = title;
    elements.statusBannerMessage.textContent = message;
    elements.statusBanner.classList.remove("hidden");
  }

  function hideError() {
    elements.statusBanner.classList.add("hidden");
  }

  function populateServiceDropdown(services, current) {
    const options = ['<option value="">All services</option>'];
    services.forEach(function (svc) {
      const selected = svc === current ? " selected" : "";
      options.push('<option value="' + escapeHtml(svc) + '"' + selected + ">" + escapeHtml(svc) + "</option>");
    });
    elements.serviceFilter.innerHTML = options.join("");
  }

  function fetchDashboard() {
    if (state.startDate && state.endDate && state.startDate > state.endDate) {
      showError("Invalid date range", "Start date cannot be after end date.");
      return;
    }

    if (state.activeController) {
      state.activeController.abort();
    }
    state.activeController = new AbortController();

    const params = new URLSearchParams();
    if (state.service) params.set("service", state.service);
    if (state.startDate) params.set("start_date", state.startDate);
    if (state.endDate) params.set("end_date", state.endDate);

    const url = "/api/dashboard" + (params.toString() ? "?" + params.toString() : "");
    hideError();
    setLoading(true);

    fetch(url, { signal: state.activeController.signal })
      .then(function (response) {
        return response.json().then(function (payload) {
          if (!response.ok) {
            throw new Error(payload.detail || "Request failed with status " + response.status);
          }
          return payload;
        });
      })
      .then(function (payload) {
        state.data = payload;
        if (!state.initialized) {
          state.datasetRange = payload.meta.dataset_date_range;
          state.startDate = state.datasetRange.start || "";
          state.endDate = state.datasetRange.end || "";
          elements.startDate.min = state.datasetRange.start || "";
          elements.startDate.max = state.datasetRange.end || "";
          elements.endDate.min = state.datasetRange.start || "";
          elements.endDate.max = state.datasetRange.end || "";
          elements.startDate.value = state.startDate;
          elements.endDate.value = state.endDate;
          state.initialized = true;
        }
        populateServiceDropdown(payload.meta.available_services, state.service);
        renderDashboard(payload);
      })
      .catch(function (err) {
        if (err.name === "AbortError") return;
        showError("Unable to load dashboard", err.message || "Please verify the backend is running and retry.");
      })
      .finally(function () {
        setLoading(false);
      });
  }

  function renderDashboard(data) {
    elements.datasetRangeBadge.textContent = data.meta.dataset_date_range.label;
    elements.headerScopeBadge.textContent = state.service ? state.service : "All services";

    renderKpis(data);
    renderQuality(data.data_quality);

    if (data.is_empty) {
      elements.emptyState.classList.remove("hidden");
      elements.emptyStateMessage.textContent =
        "No observations were recorded for " +
        (state.service || "the selected services") +
        " between " +
        data.meta.selected_date_label +
        ". Missing observations are never replaced with zero.";
      elements.insightPanel.classList.add("hidden");
      elements.chartSection.classList.add("hidden");
      elements.tableSection.classList.add("hidden");
      return;
    }

    elements.emptyState.classList.add("hidden");
    elements.insightPanel.classList.remove("hidden");
    elements.chartSection.classList.remove("hidden");
    elements.tableSection.classList.remove("hidden");

    renderInsight(data.insight);
    renderChart(data.daily_trends, data.insight, data.filters);
    renderTable(data.services);
  }

  function renderKpis(data) {
    const s = data.summary;
    const isPartialMissing = s.missing_observation_count > 0;
    const serviceText = s.service_count === 1 ? "1 service" : s.service_count + " services";

    elements.kpiRequests.textContent = formatInt(s.total_requests);
    elements.kpiRequestsMeta.textContent =
      data.is_empty
        ? "No recorded observations in range"
        : formatInt(s.retained_records) + " records across " + serviceText + (s.conflict_count > 0 ? " (conflict retained)" : "");

    elements.kpiErrorRate.textContent = s.weighted_error_rate === null ? "—" : formatPct(s.weighted_error_rate, 4);
    elements.kpiErrorRateMeta.textContent =
      s.total_requests > 0
        ? formatInt(s.total_errors) + " total errors" + (isPartialMissing ? " · " + s.missing_observation_count + " missing day" : "")
        : "Weighted rate unavailable (0 requests)";

    elements.kpiSpend.textContent = formatCurrency(s.valid_spend_usd);
    if (s.excluded_cost_count > 0) {
      elements.kpiSpendMeta.textContent =
        s.excluded_cost_count + " negative/invalid entry excluded from spend";
    } else {
      elements.kpiSpendMeta.textContent = "All recorded costs in range are valid";
    }
  }

  function renderInsight(insight) {
    elements.insightPanel.classList.remove("severity-critical", "severity-warning", "severity-healthy");
    if (insight.status === "critical" || insight.status === "warning" || insight.status === "healthy") {
      elements.insightPanel.classList.add("severity-" + insight.status);
    }

    elements.insightHeading.textContent = insight.title;
    elements.insightBadge.className = "status-badge " + statusClass(insight.status);
    elements.insightBadge.textContent = statusLabel(insight.status);
    elements.insightSummary.textContent = insight.summary;
    elements.insightRecommendation.textContent = insight.recommendation;

    if (insight.service && insight.status !== "insufficient_data" && state.service !== insight.service) {
      elements.insightFocusBtn.classList.remove("hidden");
      elements.insightFocusBtn.textContent = "Focus on " + insight.service;
      elements.insightFocusBtn.dataset.service = insight.service;
    } else {
      elements.insightFocusBtn.classList.add("hidden");
    }

    if (insight.metrics && insight.windows) {
      const m = insight.metrics;
      const deltaClass =
        m.delta_pp >= 0.5 ? "text-critical" : m.delta_pp >= 0.1 ? "text-warning" : m.delta_pp <= 0 ? "text-healthy" : "";
      const p95Text =
        m.previous_peak_p95_ms !== null && m.recent_peak_p95_ms !== null
          ? formatLatency(m.previous_peak_p95_ms) + " \u2192 " + formatLatency(m.recent_peak_p95_ms)
          : "Insufficient latency data";

      elements.insightMetrics.innerHTML = [
        {
          label: "Preceding 7d (" + insight.windows.previous.label + ")",
          value: formatPct(m.previous_error_rate, 2),
          cls: "",
        },
        {
          label: "Latest 7d (" + insight.windows.recent.label + ")",
          value: formatPct(m.recent_error_rate, 2),
          cls: "",
        },
        {
          label: "Error-rate shift",
          value: m.delta_pp === null ? "—" : (m.delta_pp >= 0 ? "+" : "") + m.delta_pp.toFixed(2) + " pp",
          cls: deltaClass,
        },
        {
          label: "Peak daily P95 latency",
          value: p95Text,
          cls: "",
        },
      ]
        .map(function (box) {
          return (
            '<div class="insight-metric-box">' +
            '<div class="insight-metric-label">' + escapeHtml(box.label) + "</div>" +
            '<div class="insight-metric-value ' + box.cls + '">' + escapeHtml(box.value) + "</div>" +
            "</div>"
          );
        })
        .join("");
      elements.insightMetrics.classList.remove("hidden");
    } else {
      elements.insightMetrics.innerHTML = "";
      elements.insightMetrics.classList.add("hidden");
    }

    if (insight.disclosures && insight.disclosures.length > 0) {
      elements.insightDisclosures.innerHTML =
        "<strong>Data coverage notes:</strong><ul>" +
        insight.disclosures.map(function (d) { return "<li>" + escapeHtml(d) + "</li>"; }).join("") +
        "</ul>";
      elements.insightDisclosures.classList.remove("hidden");
    } else {
      elements.insightDisclosures.innerHTML = "";
      elements.insightDisclosures.classList.add("hidden");
    }
  }

  function renderChart(trends, insight, filters) {
    const svg = elements.trendChart;
    const tooltip = elements.chartTooltip;
    tooltip.classList.add("hidden");

    const scopeLabel = filters.service ? filters.service : "All services";
    elements.chartSubtitle.textContent =
      "Weighted daily error rate (%) \u2014 " + scopeLabel + " (" + state.data.meta.selected_date_label + ")";

    if (!trends || trends.length === 0) {
      svg.innerHTML = "";
      elements.chartNote.textContent = "No daily points available for the selected window.";
      return;
    }

    const width = 880;
    const height = 270;
    const padLeft = 56;
    const padRight = 22;
    const padTop = 18;
    const padBottom = 38;
    const plotW = width - padLeft - padRight;
    const plotH = height - padTop - padBottom;

    const validRates = trends
      .map(function (d) { return d.error_rate; })
      .filter(function (v) { return v !== null && v !== undefined; });

    const rawMax = validRates.length ? Math.max.apply(null, validRates) : 1;
    const niceMax = computeNiceMax(rawMax);
    const yTicks = 4;

    function xFor(idx) {
      if (trends.length === 1) return padLeft + plotW / 2;
      return padLeft + (idx / (trends.length - 1)) * plotW;
    }

    function yFor(val) {
      return padTop + plotH - (val / niceMax) * plotH;
    }

    const parts = [];

    // Highlight latest 7-day comparison band when available.
    const recentWindow = insight && insight.windows ? insight.windows.recent : null;
    if (recentWindow && insight.status !== "insufficient_data") {
      const bandIndices = [];
      trends.forEach(function (d, i) {
        if (d.date >= recentWindow.start && d.date <= recentWindow.end) {
          bandIndices.push(i);
        }
      });
      if (bandIndices.length >= 1) {
        const startX = bandIndices[0] === 0 ? padLeft : xFor(bandIndices[0]) - (plotW / Math.max(trends.length - 1, 1)) * 0.35;
        const endX = xFor(bandIndices[bandIndices.length - 1]) + (bandIndices.length === trends.length ? 0 : 4);
        const clampedStart = Math.max(padLeft, startX);
        const clampedEnd = Math.min(padLeft + plotW, endX);
        if (clampedEnd > clampedStart) {
          parts.push(
            '<rect class="chart-band" x="' + clampedStart.toFixed(1) + '" y="' + padTop + '" width="' +
            (clampedEnd - clampedStart).toFixed(1) + '" height="' + plotH + '"></rect>'
          );
        }
        elements.legendWindow.classList.remove("hidden");
      } else {
        elements.legendWindow.classList.add("hidden");
      }
    } else {
      elements.legendWindow.classList.add("hidden");
    }

    // Horizontal grid lines and Y labels.
    for (let t = 0; t <= yTicks; t++) {
      const val = (niceMax / yTicks) * t;
      const y = yFor(val);
      parts.push(
        '<line class="' + (t === 0 ? "chart-axis-line" : "chart-grid-line") +
        '" x1="' + padLeft + '" y1="' + y.toFixed(1) +
        '" x2="' + (width - padRight) + '" y2="' + y.toFixed(1) + '"></line>'
      );
      const labelDigits = niceMax < 1 ? 2 : niceMax < 5 ? 1 : 1;
      parts.push(
        '<text class="chart-axis-label" x="' + (padLeft - 8) + '" y="' + (y + 4).toFixed(1) +
        '" text-anchor="end">' + val.toFixed(labelDigits) + "%</text>"
      );
    }

    // Break line and area segments over missing observations (never zero-fill).
    const segments = [];
    let currentSeg = [];
    trends.forEach(function (d, i) {
      if (d.has_data && d.error_rate !== null) {
        currentSeg.push({ x: xFor(i), y: yFor(d.error_rate) });
      } else if (currentSeg.length > 0) {
        segments.push(currentSeg);
        currentSeg = [];
      }
    });
    if (currentSeg.length > 0) segments.push(currentSeg);

    const baselineY = padTop + plotH;
    segments.forEach(function (seg) {
      if (seg.length >= 2) {
        const linePath = seg
          .map(function (p, i) { return (i === 0 ? "M" : "L") + p.x.toFixed(1) + "," + p.y.toFixed(1); })
          .join(" ");
        const areaPath =
          linePath +
          " L" + seg[seg.length - 1].x.toFixed(1) + "," + baselineY +
          " L" + seg[0].x.toFixed(1) + "," + baselineY + " Z";
        parts.push('<path class="chart-area" d="' + areaPath + '"></path>');
        parts.push('<path class="chart-line" d="' + linePath + '"></path>');
      }
    });

    // Crosshair (updated on hover/focus).
    parts.push('<line id="chart-crosshair" class="chart-crosshair hidden" x1="0" y1="' + padTop + '" x2="0" y2="' + baselineY + '"></line>');

    // X-axis labels (aim for ~6-8 readable labels).
    const maxLabels = 7;
    const step = trends.length <= maxLabels ? 1 : Math.ceil((trends.length - 1) / (maxLabels - 1));
    trends.forEach(function (d, i) {
      if (i % step === 0 || i === trends.length - 1) {
        const x = xFor(i);
        const anchor = i === 0 ? "start" : i === trends.length - 1 ? "end" : "middle";
        parts.push(
          '<text class="chart-axis-label" x="' + x.toFixed(1) + '" y="' + (height - 12) +
          '" text-anchor="' + anchor + '">' + escapeHtml(formatShortDate(d.date)) + "</text>"
        );
      }
    });

    // Visible data markers.
    trends.forEach(function (d, i) {
      const x = xFor(i);
      if (d.has_data && d.error_rate !== null) {
        const y = yFor(d.error_rate);
        const cls = d.has_conflict ? "chart-dot-conflict" : "chart-dot";
        const r = d.has_conflict ? 4.2 : 3.2;
        parts.push('<circle id="chart-dot-' + i + '" class="' + cls + '" cx="' + x.toFixed(1) + '" cy="' + y.toFixed(1) + '" r="' + r + '"></circle>');
      } else {
        // Missing day marker along baseline (never plotted as a valid 0% line point).
        parts.push('<circle id="chart-dot-' + i + '" class="chart-dot-missing" cx="' + x.toFixed(1) + '" cy="' + baselineY + '" r="3.8"></circle>');
      }
    });

    // Interactive hover/focus hitboxes.
    const bandW = trends.length === 1 ? plotW : Math.max(18, plotW / Math.max(trends.length - 1, 1));
    trends.forEach(function (d, i) {
      const x = xFor(i);
      const label = d.has_data && d.error_rate !== null
        ? d.date + ": " + d.error_rate.toFixed(2) + "% error rate"
        : d.date + ": missing data";
      parts.push(
        '<rect class="chart-hitbox" data-index="' + i + '" x="' + (x - bandW / 2).toFixed(1) +
        '" y="' + padTop + '" width="' + bandW.toFixed(1) + '" height="' + plotH +
        '" tabindex="0" role="button" aria-label="' + escapeHtml(label) + '"></rect>'
      );
    });

    svg.innerHTML = parts.join("");

    const crosshair = svg.querySelector("#chart-crosshair");
    let activeIdx = null;

    function showTooltip(idx) {
      if (activeIdx !== null) {
        const prevDot = svg.querySelector("#chart-dot-" + activeIdx);
        if (prevDot) prevDot.classList.remove("chart-dot-active");
      }
      activeIdx = idx;
      const point = trends[idx];
      const dot = svg.querySelector("#chart-dot-" + idx);
      if (dot) dot.classList.add("chart-dot-active");

      const xSvg = xFor(idx);
      crosshair.setAttribute("x1", xSvg.toFixed(1));
      crosshair.setAttribute("x2", xSvg.toFixed(1));
      crosshair.classList.remove("hidden");

      const notes = [];
      if (point.has_conflict) notes.push("Includes conflicting observation(s) retained in totals.");
      if (point.missing_services && point.missing_services.length > 0) {
        notes.push("Missing: " + point.missing_services.join(", ") + ".");
      }

      if (point.has_data) {
        tooltip.innerHTML =
          '<div class="tooltip-date">' + escapeHtml(formatShortDate(point.date) + " (" + point.date + ")") + "</div>" +
          '<div class="tooltip-row"><span>Error rate</span><strong>' + escapeHtml(formatPct(point.error_rate, 3)) + "</strong></div>" +
          '<div class="tooltip-row"><span>Errors</span><strong>' + escapeHtml(formatInt(point.errors)) + "</strong></div>" +
          '<div class="tooltip-row"><span>Requests</span><strong>' + escapeHtml(formatInt(point.requests)) + "</strong></div>" +
          '<div class="tooltip-row"><span>Peak P95</span><strong>' + escapeHtml(formatLatency(point.peak_p95_ms)) + "</strong></div>" +
          (notes.length ? '<div class="tooltip-note">' + escapeHtml(notes.join(" ")) + "</div>" : "");
      } else {
        tooltip.innerHTML =
          '<div class="tooltip-date">' + escapeHtml(formatShortDate(point.date) + " (" + point.date + ")") + "</div>" +
          '<div class="tooltip-row"><span>Status</span><strong>No data recorded</strong></div>' +
          (notes.length ? '<div class="tooltip-note">' + escapeHtml(notes.join(" ")) + "</div>" : "");
      }

      tooltip.classList.remove("hidden");

      const svgRect = svg.getBoundingClientRect();
      const wrapRect = elements.chartWrapper.getBoundingClientRect();
      const xPx = (xSvg / width) * svgRect.width + (svgRect.left - wrapRect.left);
      const tooltipW = tooltip.offsetWidth || 210;
      let left = xPx + 14;
      if (left + tooltipW > wrapRect.width - 4) {
        left = xPx - tooltipW - 14;
      }
      left = Math.max(4, left);
      tooltip.style.left = left + "px";
      tooltip.style.top = "12px";
    }

    function hideTooltip() {
      if (activeIdx !== null) {
        const prevDot = svg.querySelector("#chart-dot-" + activeIdx);
        if (prevDot) prevDot.classList.remove("chart-dot-active");
        activeIdx = null;
      }
      crosshair.classList.add("hidden");
      tooltip.classList.add("hidden");
    }

    svg.querySelectorAll(".chart-hitbox").forEach(function (box) {
      const idx = parseInt(box.getAttribute("data-index"), 10);
      box.addEventListener("mouseenter", function () { showTooltip(idx); });
      box.addEventListener("focus", function () { showTooltip(idx); });
      box.addEventListener("mouseleave", hideTooltip);
      box.addEventListener("blur", hideTooltip);
    });

    svg.addEventListener("mouseleave", hideTooltip);

    const missingDays = trends.filter(function (d) { return !d.has_data || (d.missing_services && d.missing_services.length > 0); }).length;
    const conflictDays = trends.filter(function (d) { return d.has_conflict; }).length;
    const noteParts = ["Hover or tab across data points for exact daily totals."];
    if (missingDays > 0) noteParts.push(missingDays + " day(s) have missing service observations (never replaced with zero).");
    if (conflictDays > 0) noteParts.push(conflictDays + " day(s) include conflicting observations retained in totals.");
    elements.chartNote.textContent = noteParts.join(" ");
  }

  function computeNiceMax(rawMax) {
    if (!rawMax || rawMax <= 0) return 1;
    const padded = rawMax * 1.15;
    if (padded <= 0.5) return Math.ceil(padded * 10) / 10;
    if (padded <= 2) return Math.ceil(padded * 4) / 4;
    if (padded <= 5) return Math.ceil(padded * 2) / 2;
    return Math.ceil(padded);
  }

  function renderTable(services) {
    const query = state.search.trim().toLowerCase();
    let rows = services.slice();
    if (query) {
      rows = rows.filter(function (s) {
        return s.service.toLowerCase().indexOf(query) !== -1;
      });
    }

    const statusOrder = { critical: 3, warning: 2, healthy: 1 };
    const key = state.sortKey;
    const dir = state.sortDir === "asc" ? 1 : -1;

    rows.sort(function (a, b) {
      if (key === "service") {
        return a.service.localeCompare(b.service) * dir;
      }
      if (key === "status") {
        const diff = (statusOrder[a.status] || 0) - (statusOrder[b.status] || 0);
        return diff !== 0 ? diff * dir : a.service.localeCompare(b.service);
      }
      const va = a[key];
      const vb = b[key];
      if (va === null || va === undefined) return 1;
      if (vb === null || vb === undefined) return -1;
      if (va === vb) return a.service.localeCompare(b.service);
      return (va < vb ? -1 : 1) * dir;
    });

    // Update header aria-sort states.
    document.querySelectorAll(".data-table th").forEach(function (th) {
      const btn = th.querySelector(".sort-btn");
      if (!btn) return;
      if (btn.dataset.sort === state.sortKey) {
        th.setAttribute("aria-sort", state.sortDir === "asc" ? "ascending" : "descending");
      } else {
        th.setAttribute("aria-sort", "none");
      }
    });

    elements.tableCount.textContent = rows.length + (rows.length === 1 ? " service" : " services");

    if (rows.length === 0) {
      elements.servicesTbody.innerHTML =
        '<tr class="no-hover"><td colspan="7" class="table-placeholder">No services match "' +
        escapeHtml(state.search.trim()) + '".</td></tr>';
      return;
    }

    elements.servicesTbody.innerHTML = rows
      .map(function (s) {
        const isSelected = state.service === s.service;
        const tags = [];
        if (s.conflict_days && s.conflict_days.length > 0) {
          tags.push('<span class="service-tag" title="Conflicting records retained on ' + escapeHtml(s.conflict_days.join(", ")) + '">Conflict</span>');
        }
        if (s.missing_days && s.missing_days.length > 0) {
          tags.push('<span class="service-tag" title="Missing observation on ' + escapeHtml(s.missing_days.join(", ")) + '">' + s.missing_days.length + " missing</span>");
        }
        if (s.excluded_cost_count > 0) {
          tags.push('<span class="service-tag" title="Negative/invalid cost excluded from valid spend">Cost excl.</span>');
        }
        if (s.excluded_latency_count > 0) {
          tags.push('<span class="service-tag" title="Null latency excluded from P95 calculation">Null P95</span>');
        }

        return (
          '<tr data-service="' + escapeHtml(s.service) + '"' + (isSelected ? ' class="selected-row"' : "") + ">" +
          '<td><div class="service-cell">' +
          '<button type="button" class="service-name-btn" data-service="' + escapeHtml(s.service) + '">' +
          escapeHtml(s.service) + "</button>" + tags.join("") +
          "</div></td>" +
          '<td class="num-col">' + escapeHtml(formatInt(s.requests)) + "</td>" +
          '<td class="num-col">' + escapeHtml(formatInt(s.errors)) + "</td>" +
          '<td class="num-col">' + escapeHtml(formatPct(s.error_rate, 2)) + "</td>" +
          '<td class="num-col">' + escapeHtml(formatLatency(s.peak_p95_ms)) + "</td>" +
          '<td class="num-col">' + escapeHtml(formatCurrency(s.valid_cost_usd)) + "</td>" +
          '<td><span class="status-badge ' + statusClass(s.status) + '">' + escapeHtml(statusLabel(s.status)) + "</span></td>" +
          "</tr>"
        );
      })
      .join("");

    elements.servicesTbody.querySelectorAll("tr[data-service]").forEach(function (tr) {
      tr.addEventListener("click", function () {
        const svc = tr.getAttribute("data-service");
        toggleServiceSelection(svc);
      });
    });
  }

  function toggleServiceSelection(svc) {
    state.service = state.service === svc ? "" : svc;
    elements.serviceFilter.value = state.service;
    fetchDashboard();
  }

  function renderQuality(dq) {
    const ds = dq.dataset_summary;
    const issues = dq.issues || [];
    const warningCount = issues.filter(function (i) { return i.severity === "warning"; }).length;

    elements.qualityBadge.className = "status-badge " + (warningCount > 0 ? "status-warning" : issues.length > 0 ? "status-neutral" : "status-healthy");
    elements.qualityBadge.textContent = issues.length + (issues.length === 1 ? " issue" : " issues") + " in view";

    elements.qualitySummaryMeta.textContent =
      ds.original_records + " original \u2192 " + ds.retained_records + " retained records \u00b7 " +
      ds.distinct_service_days + " distinct service-days";

    elements.reconciliationGrid.innerHTML = [
      { label: "Original records", value: formatInt(ds.original_records) },
      { label: "Exact duplicates removed", value: formatInt(ds.removed_duplicates) },
      { label: "Retained records", value: formatInt(ds.retained_records) },
      { label: "Distinct service-days", value: formatInt(ds.distinct_service_days) },
      { label: "Normalized services", value: formatInt(ds.normalized_services) },
      { label: "Missing / null / negative flags", value: formatInt(ds.missing_observation_count + ds.missing_latency_count + ds.negative_cost_count) },
    ]
      .map(function (item) {
        return (
          '<div class="recon-box">' +
          '<div class="recon-label">' + escapeHtml(item.label) + "</div>" +
          '<div class="recon-value">' + escapeHtml(item.value) + "</div>" +
          "</div>"
        );
      })
      .join("");

    if (issues.length === 0) {
      elements.issuesList.innerHTML =
        '<div class="issue-item issue-info"><p class="issue-desc">No data quality issues detected in the current selection.</p></div>';
      return;
    }

    elements.issuesList.innerHTML = issues
      .map(function (issue) {
        const cls = issue.severity === "warning" ? "issue-warning" : "issue-info";
        return (
          '<article class="issue-item ' + cls + '">' +
          '<div class="issue-header">' +
          '<span class="issue-title">' + escapeHtml(issue.title) + "</span>" +
          '<span class="issue-type">' + escapeHtml(humanizeIssueType(issue.type)) + "</span>" +
          "</div>" +
          '<p class="issue-desc">' + escapeHtml(issue.description) + "</p>" +
          '<p class="issue-handling"><strong>Handling:</strong> ' + escapeHtml(issue.handling) + "</p>" +
          "</article>"
        );
      })
      .join("");
  }

  function resetAllFilters() {
    state.service = "";
    state.search = "";
    state.sortKey = "errors";
    state.sortDir = "desc";
    if (state.datasetRange) {
      state.startDate = state.datasetRange.start || "";
      state.endDate = state.datasetRange.end || "";
    } else {
      state.startDate = "";
      state.endDate = "";
    }
    elements.serviceFilter.value = "";
    elements.serviceSearch.value = "";
    elements.startDate.value = state.startDate;
    elements.endDate.value = state.endDate;
    fetchDashboard();
  }

  // Event listeners.
  elements.serviceFilter.addEventListener("change", function (e) {
    state.service = e.target.value;
    fetchDashboard();
  });

  elements.startDate.addEventListener("change", function (e) {
    state.startDate = e.target.value;
    fetchDashboard();
  });

  elements.endDate.addEventListener("change", function (e) {
    state.endDate = e.target.value;
    fetchDashboard();
  });

  elements.serviceSearch.addEventListener("input", function (e) {
    state.search = e.target.value;
    if (state.data && !state.data.is_empty) {
      renderTable(state.data.services);
    }
  });

  elements.resetFilters.addEventListener("click", resetAllFilters);
  elements.emptyResetBtn.addEventListener("click", resetAllFilters);
  elements.retryBtn.addEventListener("click", fetchDashboard);

  elements.insightFocusBtn.addEventListener("click", function () {
    const svc = elements.insightFocusBtn.dataset.service;
    if (svc) {
      state.service = svc;
      elements.serviceFilter.value = svc;
      fetchDashboard();
    }
  });

  document.querySelectorAll(".sort-btn").forEach(function (btn) {
    btn.addEventListener("click", function () {
      const key = btn.dataset.sort;
      if (state.sortKey === key) {
        state.sortDir = state.sortDir === "asc" ? "desc" : "asc";
      } else {
        state.sortKey = key;
        state.sortDir = key === "service" ? "asc" : "desc";
      }
      if (state.data && !state.data.is_empty) {
        renderTable(state.data.services);
      }
    });
  });

  // Initial load.
  fetchDashboard();
})();
