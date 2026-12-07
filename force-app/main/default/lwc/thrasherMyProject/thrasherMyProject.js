import { LightningElement, api } from 'lwc';
import { ShowToastEvent } from 'lightning/platformShowToastEvent';
import getJobSummary from '@salesforce/apex/ThrasherInsightsController.getJobSummary';
import getPortalUpdate from '@salesforce/apex/ThrasherInsightsController.getPortalUpdate';
import payInvoice from '@salesforce/apex/ThrasherInsightsController.payInvoice';
import LOGO from '@salesforce/resourceUrl/Thrasher_Logo_White';

const POLL_MS = 1500;
const POLL_LIMIT = 20;
const PAID_PREFIX = 'Payment received';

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
    logoUrl = LOGO;
    loading = true;
    paying;
    payAmount;
    submitting = false;
    updating = false;

    connectedCallback() {
        this.load();
    }

    disconnectedCallback() {
        this.stopped = true;
    }

    async load() {
        this.loading = true;
        try {
            const job = await getJobSummary({ accountId: this.recordId || null });
            this.job = job;
            this.error = undefined;
            if (job.pendingRequestId) {
                this.awaitUpdate(job.pendingRequestId);
            }
        } catch (e) {
            this.error = e?.body?.message || e?.message || 'Could not load your project';
        } finally {
            this.loading = false;
        }
    }

    // Portal views are snapshots refreshed by an internal user; wait for the one we asked for.
    async awaitUpdate(requestId) {
        this.updating = true;
        try {
            for (let i = 0; i < POLL_LIMIT && !this.stopped; i++) {
                // eslint-disable-next-line @lwc/lwc/no-async-operation
                await new Promise((resolve) => setTimeout(resolve, POLL_MS));
                const fresh = await getPortalUpdate({ requestId });
                if (fresh) {
                    this.job = fresh;
                    return fresh;
                }
            }
            return undefined;
        } finally {
            this.updating = false;
        }
    }

    get updatedLabel() {
        if (this.updating) return 'Updating…';
        if (!this.job?.refreshedAt) return '';
        return `Updated ${new Date(this.job.refreshedAt).toLocaleString('en-US', { month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit' })}`;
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
        const doc = this.paying.documentNumber;
        try {
            let result = await payInvoice({ accountId: this.job.accountId, invoiceId: this.paying.id, amount: this.payAmount });
            if (result.pendingRequestId) {
                result = await this.awaitUpdate(result.pendingRequestId);
            } else {
                this.job = result;
            }
            const ok = result?.lastMessage?.startsWith(PAID_PREFIX);
            this.dispatchEvent(new ShowToastEvent({
                title: ok ? 'Payment received' : result ? 'Payment not taken' : 'Payment submitted',
                message: ok
                    ? `Applied to ${doc}. Thank you!`
                    : result ? result.lastMessage : 'Your payment is processing. Refresh in a minute to see it.',
                variant: ok ? 'success' : result ? 'error' : 'info'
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
