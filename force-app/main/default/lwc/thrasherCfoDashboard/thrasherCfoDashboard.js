import { LightningElement, track } from 'lwc';
import { NavigationMixin } from 'lightning/navigation';
import getCfoMetrics from '@salesforce/apex/ThrasherInsightsController.getCfoMetrics';

const usd = new Intl.NumberFormat('en-US', { style: 'currency', currency: 'USD', maximumFractionDigits: 0 });
const BUCKET_TONES = ['current', 'late1', 'late2', 'late3', 'late4'];

export default class ThrasherCfoDashboard extends NavigationMixin(LightningElement) {
    @track m;
    error;
    loading = true;
    rate = 7;
    daysCut = 10;
    companyAr = 5000000;
    companyDso;

    connectedCallback() {
        this.load();
    }

    async load() {
        this.loading = true;
        try {
            this.m = await getCfoMetrics({ annualRatePercent: this.rate });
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
}
