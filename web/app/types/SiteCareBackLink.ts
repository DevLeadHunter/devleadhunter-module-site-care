import type { SiteCareReturnLinkProps } from './SiteCareReturnLink'

export type SiteCareBackLinkProps = SiteCareReturnLinkProps

/** Where « back » leads: `label` names the page on the link, `returnLabel` on the button that ends a task. */
export type SiteCareBackDestination = {
  to: string
  label: string
  returnLabel: string
  shouldGoBackInHistory: boolean
}

export type SiteCareBackDestinationRule = {
  pathPrefix: string
  label: string
  returnLabel: string
}
