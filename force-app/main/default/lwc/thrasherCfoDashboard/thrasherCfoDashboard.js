import { LightningElement, track } from 'lwc';
import { NavigationMixin } from 'lightning/navigation';
import getCfoMetrics from '@salesforce/apex/ThrasherInsightsController.getCfoMetrics';
import getDsoTrend from '@salesforce/apex/ThrasherInsightsController.getDsoTrend';
import captureDsoSnapshot from '@salesforce/apex/ThrasherInsightsController.captureDsoSnapshot';
import LOGO from '@salesforce/resourceUrl/Thrasher_Logo_Color';

const usd = new Intl.NumberFormat('en-US', { style: 'currency', currency: 'USD', maximumFractionDigits: 0 });
const BUCKET_TONES = ['current', 'late1', 'late2', 'late3', 'late4'];
const TREND_WEEKS = 26;
const W = 900;
const H = 260;
const PAD = { left: 44, right: 16, top: 26, bottom: 30 };
const shortDate = new Intl.DateTimeFormat('en-US', { month: 'short', day: 'numeric', timeZone: 'UTC' });
const fmtWeek = (d) => shortDate.format(new Date(`${d}T00:00:00Z`));

export default class ThrasherCfoDashboard extends NavigationMixin(LightningElement) {
    @track m;
    logoUrl = LOGO;
    error;
    loading = true;
    rate = 7;
    daysCut = 10;
    companyAr = 5000000;
    companyDso;
    trend = [];
    targetDso = 45;
    capturing = false;

    connectedCallback() {
        this.load();
    }

    async load() {
        this.loading = true;
        try {
            const [m, trend] = await Promise.all([
                getCfoMetrics({ annualRatePercent: this.rate }),
                getDsoTrend({ weeks: TREND_WEEKS })
            ]);
            this.m = m;
            this.trend = trend || [];
            if (this.companyDso === undefined) {
                this.companyDso = Math.round(this.m.dso || 60);
            }
            this.error = undefined;
        } catch (e) {
            this.error = e?.body?.message || e?.message || 'Could not load metrics';
        } finally {
            this.loading = false;
        }
    }

    handleRefresh() {
        this.load();
    }

    handleRate(e) {
        this.rate = Number(e.target.value) || 7;
        this.load();
    }

    handleTarget(e) {
        this.targetDso = Number(e.target.value) || 0;
    }

    async handleCapture() {
        this.capturing = true;
        try {
            this.trend = (await captureDsoSnapshot({ weeks: TREND_WEEKS })) || [];
        } catch (e) {
            this.error = e?.body?.message || e?.message || 'Could not capture a snapshot';
        } finally {
            this.capturing = false;
        }
    }

    handleDays(e) {
        this.daysCut = Number(e.target.value);
    }

    handleCompanyAr(e) {
        this.companyAr = Number(e.target.value) || 0;
    }

    handleCompanyDso(e) {
        this.companyDso = Number(e.target.value) || 1;
    }

    openAccount(e) {
        this[NavigationMixin.Navigate]({
            type: 'standard__recordPage',
            attributes: { recordId: e.currentTarget.dataset.id, actionName: 'view' }
        });
    }

    get ready() {
        return !this.loading && this.m;
    }

    get kpis() {
        const m = this.m;
        const pct = m.openAr ? Math.round((m.pastDue / m.openAr) * 100) : 0;
        return [
            { key: 'ar', label: 'Open AR', value: usd.format(m.openAr), note: 'Posted invoices with a balance' },
            { key: 'dso', label: 'DSO', value: `${m.dso} days`, note: `${usd.format(m.dailyBilling)} billed per day (90-day)` },
            { key: 'pd', label: 'Past due', value: usd.format(m.pastDue), note: `${pct}% of open AR`, alert: pct > 25 },
            { key: 'cost', label: 'Cost of carrying AR', value: `${usd.format(m.monthlyCostOfAr)}/mo`, note: `at ${m.annualRate}% cost of capital` },
            { key: 'cash', label: 'Collected, last 30 days', value: usd.format(m.collected30), note: `${usd.format(m.billed90)} billed in 90 days` }
        ].map((k) => ({ ...k, cls: k.alert ? 'kpi kpi-alert' : 'kpi' }));
    }

    get pipeline() {
        const m = this.m;
        const current = m.openAr - m.pastDue;
        const parts = [
            { key: 'pd', label: 'Past due AR', amount: m.pastDue, tone: 'late3', hint: 'Collect now' },
            { key: 'cur', label: 'Current AR', amount: current, tone: 'current', hint: 'Invoiced, not yet due' },
            { key: 'ready', label: 'Ready to bill', amount: m.readyToBill, tone: 'ready', hint: 'Work done, invoice not run' },
            { key: 'wait', label: 'Awaiting closeout', amount: m.notYetBillable, tone: 'wait', hint: 'Not AR: no invoice until the crew closes the job' }
        ];
        const total = parts.reduce((s, p) => s + Math.max(p.amount, 0), 0) || 1;
        return parts.map((p) => ({
            ...p,
            display: usd.format(p.amount),
            style: `width:${Math.max((Math.max(p.amount, 0) / total) * 100, p.amount > 0 ? 2 : 0)}%`,
            barClass: `seg seg-${p.tone}`,
            dotClass: `dot seg-${p.tone}`
        }));
    }

    get aging() {
        const max = Math.max(...this.m.aging.map((b) => b.amount), 1);
        return this.m.aging.map((b, i) => ({
            ...b,
            display: usd.format(b.amount),
            countLabel: b.count === 1 ? '1 invoice' : `${b.count} invoices`,
            style: `height:${Math.max((b.amount / max) * 100, b.amount > 0 ? 3 : 0)}%`,
            barClass: `age-bar seg-${BUCKET_TONES[i]}`
        }));
    }

    get pastDueAccounts() {
        return this.m.pastDueAccounts.map((r) => ({ ...r, display: usd.format(r.balance) }));
    }

    get hasPastDue() {
        return this.m.pastDueAccounts.length > 0;
    }

    get depositsHeld() {
        return usd.format(this.m.depositsHeld);
    }

    get openJobs() {
        return this.m.openJobs;
    }

    get demoRelease() {
        return usd.format(this.daysCut * this.m.dailyBilling);
    }

    get companyRelease() {
        const dso = this.companyDso || 1;
        return usd.format((this.companyAr * this.daysCut) / dso);
    }

    get companySaving() {
        const dso = this.companyDso || 1;
        return usd.format(((this.companyAr * this.daysCut) / dso) * (this.rate / 100));
    }

    get companyMonthlyCost() {
        return usd.format((this.companyAr * this.rate) / 100 / 12);
    }

    get hasTrend() {
        return this.trend.length > 0;
    }

    get trendStats() {
        const first = this.trend[0];
        const last = this.trend[this.trend.length - 1];
        const drop = first.dso - last.dso;
        const daily = last.dailyBilling || this.m.dailyBilling || 0;
        const gap = last.dso - this.targetDso;
        return {
            startLabel: `Week of ${fmtWeek(first.weekOf)}`,
            start: first.dso,
            end: last.dso,
            delta: `${drop >= 0 ? '▼' : '▲'} ${Math.abs(drop).toFixed(1)} days`,
            deltaCls: drop >= 0 ? 'good' : 'bad',
            released: usd.format(Math.max(drop, 0) * daily),
            toTarget: gap > 0 ? `${gap.toFixed(1)} days to go` : 'On target'
        };
    }

    get chart() {
        const pts = this.trend;
        const values = pts.map((p) => Number(p.dso)).concat([Number(this.targetDso) || 0]);
        const lo = Math.max(0, Math.floor((Math.min(...values) - 5) / 10) * 10);
        const hi = Math.ceil((Math.max(...values) + 5) / 10) * 10;
        const left = PAD.left;
        const right = W - PAD.right;
        const top = PAD.top;
        const bottom = H - PAD.bottom;
        const x = (i) => (pts.length === 1 ? (left + right) / 2 : left + ((right - left) * i) / (pts.length - 1));
        const y = (v) => bottom - ((v - lo) / (hi - lo || 1)) * (bottom - top);
        const coords = pts.map((p, i) => [x(i), y(Number(p.dso))]);
        const line = coords.map(([a, b]) => `${a.toFixed(1)},${b.toFixed(1)}`).join(' ');
        const grid = [];
        const step = hi - lo > 60 ? 20 : 10;
        for (let v = lo; v <= hi; v += step) {
            grid.push({ key: `g${v}`, labelKey: `gl${v}`, y: y(v), label: `${v}d`, labelX: left - 6, labelY: y(v) + 4 });
        }
        const every = Math.max(1, Math.ceil(pts.length / 9));
        return {
            viewBox: `0 0 ${W} ${H}`,
            left,
            right,
            top,
            bottom,
            tickY: H - 8,
            grid,
            line,
            area: `${left},${bottom} ${line} ${coords.length ? coords[coords.length - 1][0] : left},${bottom}`,
            targetY: y(Number(this.targetDso) || 0),
            targetLabelY: y(Number(this.targetDso) || 0) - 6,
            points: pts.map((p, i) => ({
                key: p.weekOf,
                x: coords[i][0],
                y: coords[i][1],
                cls: p.source === 'Captured' ? 'pt-cap' : 'pt-hist',
                title: `Week of ${fmtWeek(p.weekOf)}: ${p.dso} days DSO, ${usd.format(p.openAr || 0)} open AR (${p.source})`
            })),
            notes: pts
                .map((p, i) => ({ p, i }))
                .filter(({ p }) => p.note)
                .map(({ p, i }, k) => ({
                    key: `n${p.weekOf}`,
                    labelKey: `nl${p.weekOf}`,
                    x: coords[i][0],
                    textX: coords[i][0] + 4,
                    textY: top - 10 + (k % 2) * 12,
                    note: p.note
                })),
            ticks: pts
                .map((p, i) => ({ key: `t${p.weekOf}`, x: coords[i][0], label: fmtWeek(p.weekOf), i }))
                .filter((t) => t.i % every === 0 || t.i === pts.length - 1)
        };
    }
}
