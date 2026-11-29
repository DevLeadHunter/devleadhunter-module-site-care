import type { RouteLocationRaw } from 'vue-router'

export type SiteCareBackLinkProps = {
  to: RouteLocationRaw
  shouldGoBackInHistory: boolean
}

export type SiteCareBackDestination = {
  to: string
  label: string
  shouldGoBackInHistory: boolean
}

export type SiteCareBackDestinationRule = {
  pathPrefix: string
  label: string
}
