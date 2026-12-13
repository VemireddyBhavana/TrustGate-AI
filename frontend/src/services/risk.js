export const concernLabels = {
  insufficient_evidence: 'Insufficient evidence',
  lower_observed_concern: 'Lower observed concern',
  elevated_concern: 'Elevated concern',
  high_concern: 'High concern',
  restricted: 'Restricted',
}

const inr = new Intl.NumberFormat('en-IN', { style: 'currency', currency: 'INR' })
export const money = amount => inr.format(amount / 100)
export const readable = key => key.replaceAll('_', ' ').replace(/^./, first => first.toUpperCase())
