import { LightningElement, api } from 'lwc';
import { ShowToastEvent } from 'lightning/platformShowToastEvent';
import getJobSummary from '@salesforce/apex/ThrasherInsightsController.getJobSummary';
import payInvoice from '@salesforce/apex/ThrasherInsightsController.payInvoice';

const usd = new Intl.NumberFormat('en-US', { style: 'currency', currency: 'USD', minimumFractionDigits: 2 });
const STAGES = ['Signed', 'Deposit Paid', 'Installation', 'Final Invoice', 'Paid in Full'];
const STATUS_TONE = {
    Invoiced: 'chip chip-done',
    'Ready for Invoicing': 'chip chip-ready',
    'Waiting for Milestone Accomplishment': 'chip chip-wait'
};
const STATUS_TEXT = {
    Invoiced: 'Invoiced',
    'Ready for Invoicing': 'Being invoiced',
    'Waiting for Milestone Accomplishment': 'Due at completion'
};

function fmtDate(d) {
    if (!d) return '';
    const [y, m, day] = d.split('-').map(Number);
    return new Date(y, m - 1, day).toLocaleDateString('en-US', { month: 'short', day: 'numeric', year: 'numeric' });
}

export default class ThrasherMyProject extends LightningElement {
    @api recordId;
    job;
    error;
    loading = true;
    paying;
    payAmount;
    submitting = false;

    connectedCallback() {
        this.load();
    }

    async load() {
        this.loading = true;
        try {
            this.job = await getJobSummary({ accountId: this.recordId || null });
            this.error = undefined;
        } catch (e) {
            this.error = e?.body?.message || e?.message || 'Could not load your project';
        } finally {
            this.loading = false;
        }
    }

    get ready() {
        return !this.loading && this.job;
    }

    get hasJob() {
        return this.job?.hasJob;
    }

    get steps() {
        const at = this.job.stageIndex;
        return STAGES.map((label, i) => ({
            label,
            key: label,
            cls: i < at ? 'step step-done' : i === at ? 'step step-current' : 'step',
            num: i + 1
        }));
    }

    get signed() {
        return fmtDate(this.job.signedDate);
    }

    get financingNote() {
        if (this.job.specialFinancing) {
            return `Financed: ${this.job.financingPlan || 'special financing'}`;
        }
        return this.job.sameDaySigning ? 'Same-day signing discount applied (5%)' : '';
    }

    get tiles() {
        const j = this.job;
        return [
            { key: 'c', label: 'Project total', value: usd.format(j.contract), note: 'Including change orders' },
            { key: 'p', label: 'Paid to date', value: usd.format(j.paid), note: `${j.payments.length} payment(s)` },
            { key: 'd', label: 'Due now', value: usd.format(j.dueNow), note: j.dueNow > 0 ? 'On open invoices' : 'You are all caught up', cls: j.dueNow > 0 ? 'tile tile-due' : 'tile' },
            { key: 'n', label: 'Due at completion', value: usd.format(j.notYetBilled), note: 'Invoiced only when each job is finished' }
        ].map((t) => ({ cls: 'tile', ...t }));
    }

    get scopes() {
        return this.job.scopes.map((s) => {
            const woStatus = s.workOrderStatus || 'Scheduling';
            const done = woStatus === 'Completed' || woStatus === 'Closed';
            return {
                ...s,
                key: s.productId,
                qtyLabel: s.soldQuantity !== s.quantity ? `${s.quantity} (was ${s.soldQuantity})` : `${s.quantity}`,
                contractLabel: usd.format(s.contract),
                dueLabel: usd.format(s.dueNow),
                paidLabel: usd.format(s.paid),
                hasChange: s.changeOrders !== 0,
                changeLabel: usd.format(s.changeOrders),
                woLabel: done ? 'Work complete' : woStatus === 'In Progress' ? 'Crew on site' : 'Scheduled',
                woCls: done ? 'badge badge-done' : woStatus === 'In Progress' ? 'badge badge-live' : 'badge',
                milestones: s.milestones.map((m, i) => ({
                    key: `${s.productId}-${i}`,
                    label: m.isChangeOrder
                        ? `Change order ${m.kind === 'Date' ? 'deposit' : 'completion'} adjustment`
                        : m.kind === 'Date' ? 'Deposit (20%)' : 'Completion (80%)',
                    amount: usd.format(m.amount),
                    chip: STATUS_TONE[m.status] || 'chip',
                    status: STATUS_TEXT[m.status] || m.status,
                    cls: m.isChangeOrder ? 'ms ms-co' : 'ms'
                }))
            };
        });
    }

    get invoices() {
        return this.job.invoices.map((r) => ({
            ...r,
            dateLabel: fmtDate(r.invoiceDate),
            dueLabel: fmtDate(r.dueDate),
            totalLabel: usd.format(r.total),
            balanceLabel: usd.format(r.balance),
            open: r.balance > 0,
            statusLabel: r.balance <= 0 ? 'Paid' : r.isPastDue ? 'Past due' : 'Open',
            statusCls: r.balance <= 0 ? 'chip chip-done' : r.isPastDue ? 'chip chip-late' : 'chip chip-ready'
        }));
    }

    get payments() {
        return this.job.payments.map((p) => ({
            ...p,
            dateLabel: fmtDate(p.paymentDate),
            amountLabel: usd.format(p.amount)
        }));
    }

    get hasPayments() {
        return this.job.payments.length > 0;
    }

    startPay(e) {
        const inv = this.job.invoices.find((r) => r.id === e.currentTarget.dataset.id);
        this.paying = { ...inv, balanceLabel: usd.format(inv.balance) };
        this.payAmount = inv.balance;
    }

    cancelPay() {
        this.paying = undefined;
    }

    handleAmount(e) {
        this.payAmount = Number(e.target.value);
    }

    async confirmPay() {
        this.submitting = true;
        try {
            this.job = await payInvoice({ accountId: this.job.accountId, invoiceId: this.paying.id, amount: this.payAmount });
            this.dispatchEvent(new ShowToastEvent({
                title: 'Payment received',
                message: `${usd.format(this.payAmount)} applied to ${this.paying.documentNumber}. Thank you!`,
                variant: 'success'
            }));
            this.paying = undefined;
        } catch (e) {
            this.dispatchEvent(new ShowToastEvent({
                title: 'Payment not taken',
                message: e?.body?.message || e?.message,
                variant: 'error'
            }));
        } finally {
            this.submitting = false;
        }
    }
}
