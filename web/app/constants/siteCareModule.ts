import type { ProductModuleKey } from '~/types/ProductModule'
import type { DashboardModuleDefinition, UiSidebarGroup } from '~/types/UiSidebar'
import type { SiteCareBackDestination, SiteCareBackDestinationRule } from '../types/SiteCareBackLink'
import type { SiteCareHomeBlockKey, SiteCareHomeBlockLinks } from '../types/SiteCareHomeBlock'
import { MODULE_ASSISTANT_ICON, MODULE_ASSISTANT_LABEL } from '~/constants/moduleAssistant'

export const SITE_CARE_MODULE_KEY: ProductModuleKey = 'site-care'

export const SITE_CARE_SECTION_PATH: string = '/dashboard/site-care'

export const SITE_CARE_SITES_PATH: string = `${SITE_CARE_SECTION_PATH}/sites`

export const SITE_CARE_SITES_WRITING_PATH: string = `${SITE_CARE_SITES_PATH}/writing`

export const SITE_CARE_CONTACTED_PATH: string = `${SITE_CARE_SECTION_PATH}/contacted`

export const SITE_CARE_SEARCH_PATH: string = `${SITE_CARE_SECTION_PATH}/search`

export const SITE_CARE_WATCH_PATH: string = `${SITE_CARE_SECTION_PATH}/watch`

export const SITE_CARE_CARE_PLANS_PATH: string = `${SITE_CARE_SECTION_PATH}/care-plans`

export const SITE_CARE_ASSISTANT_PATH: string = `${SITE_CARE_SECTION_PATH}/assistant`

export const SITE_CARE_SETTINGS_PATH: string = '/dashboard/settings/site-care'

/** The key the assistant's conversation is kept under, shared by its page and by the emails written from it. */
export const SITE_CARE_ASSISTANT_CONVERSATION_KEY: string = 'site-care'

export const SITE_CARE_HOME_LABEL: string = 'Accueil'

export const SITE_CARE_HOME_RETURN_LABEL: string = 'Revenir à l’accueil'

export const SITE_CARE_TO_CONTACT_LABEL: string = 'À contacter'

export const SITE_CARE_CONTACTED_LABEL: string = 'Contactés'

export const SITE_CARE_ISSUE_QUERY_NAME: string = 'issue'

export const SITE_CARE_SEARCHED_WORDS_QUERY_NAME: string = 'q'

/** The sites the assistant prepared, as its writing page reads them: `?sites=1,2,3`. */
export const SITE_CARE_WRITTEN_SITES_QUERY_NAME: string = 'sites'

export const SITE_CARE_EVERY_ISSUE_KEY: string = 'all'

export const SITE_CARE_OUTDATED_ISSUE_KEY: string = 'outdated'

export const SITE_CARE_TO_CONTACT_PAGE_SIZE: number = 30

/** How long the typing has to pause before the list reads the words typed. */
export const SITE_CARE_SEARCH_DELAY_MILLISECONDS: number = 250

/** The lists kept between visits, so coming back from a sheet shows them at once while they are read again. */
export const SITE_CARE_HOME_PAGE_STATE_KEY: string = 'site-care-home-page'

export const SITE_CARE_TO_CONTACT_PAGE_STATE_KEY: string = 'site-care-to-contact-page'

export const SITE_CARE_CONTACTED_PAGE_STATE_KEY: string = 'site-care-contacted-page'

export const SITE_CARE_OPEN_CONTACTED_GROUPS_STATE_KEY: string = 'site-care-open-contacted-groups'

export const SITE_CARE_STOP_CONTACTING_LABEL: string = 'Ne pas contacter ce site'

export const SITE_CARE_TO_CONTACT_BACK_DESTINATION: SiteCareBackDestination = {
  to: SITE_CARE_SITES_PATH,
  label: SITE_CARE_TO_CONTACT_LABEL,
  returnLabel: 'Revenir à la liste',
  shouldGoBackInHistory: false,
}

export const SITE_CARE_CONTACTED_BACK_DESTINATION: SiteCareBackDestination = {
  to: SITE_CARE_CONTACTED_PATH,
  label: SITE_CARE_CONTACTED_LABEL,
  returnLabel: 'Revenir aux contactés',
  shouldGoBackInHistory: false,
}

export const SITE_CARE_ASSISTANT_BACK_DESTINATION: SiteCareBackDestination = {
  to: SITE_CARE_ASSISTANT_PATH,
  label: 'Conversation',
  returnLabel: 'Revenir à la conversation',
  shouldGoBackInHistory: false,
}

/** Where « back » leads by the page just left, the most precise path first. */
export const SITE_CARE_BACK_DESTINATION_RULES: SiteCareBackDestinationRule[] = [
  {
    pathPrefix: SITE_CARE_ASSISTANT_PATH,
    label: SITE_CARE_ASSISTANT_BACK_DESTINATION.label,
    returnLabel: SITE_CARE_ASSISTANT_BACK_DESTINATION.returnLabel,
  },
  {
    pathPrefix: SITE_CARE_CONTACTED_PATH,
    label: SITE_CARE_CONTACTED_BACK_DESTINATION.label,
    returnLabel: SITE_CARE_CONTACTED_BACK_DESTINATION.returnLabel,
  },
  {
    pathPrefix: SITE_CARE_SITES_PATH,
    label: SITE_CARE_TO_CONTACT_BACK_DESTINATION.label,
    returnLabel: SITE_CARE_TO_CONTACT_BACK_DESTINATION.returnLabel,
  },
  { pathPrefix: SITE_CARE_WATCH_PATH, label: 'Veille', returnLabel: 'Revenir à la veille' },
  { pathPrefix: SITE_CARE_CARE_PLANS_PATH, label: 'Clients en suivi', returnLabel: 'Revenir aux clients' },
  { pathPrefix: SITE_CARE_SECTION_PATH, label: SITE_CARE_HOME_LABEL, returnLabel: SITE_CARE_HOME_RETURN_LABEL },
  { pathPrefix: '/dashboard/notifications', label: 'Notifications', returnLabel: 'Revenir aux notifications' },
  { pathPrefix: '/dashboard/emails', label: 'Suivi des emails', returnLabel: 'Revenir au suivi des emails' },
]

export const SITE_CARE_HOME_BLOCK_LINKS: Record<SiteCareHomeBlockKey, SiteCareHomeBlockLinks> = {
  hacked: {
    to: `${SITE_CARE_SITES_PATH}?${SITE_CARE_ISSUE_QUERY_NAME}=hack`,
    rowPathPrefix: SITE_CARE_SITES_PATH,
    writingTo: `${SITE_CARE_SITES_WRITING_PATH}?${SITE_CARE_ISSUE_QUERY_NAME}=hack`,
  },
  outdated: {
    to: `${SITE_CARE_SITES_PATH}?${SITE_CARE_ISSUE_QUERY_NAME}=${SITE_CARE_OUTDATED_ISSUE_KEY}`,
    rowPathPrefix: SITE_CARE_SITES_PATH,
    writingTo: `${SITE_CARE_SITES_WRITING_PATH}?${SITE_CARE_ISSUE_QUERY_NAME}=${SITE_CARE_OUTDATED_ISSUE_KEY}`,
  },
  contacted: { to: SITE_CARE_CONTACTED_PATH, rowPathPrefix: SITE_CARE_CONTACTED_PATH, writingTo: null },
  care: { to: SITE_CARE_CARE_PLANS_PATH, rowPathPrefix: SITE_CARE_CONTACTED_PATH, writingTo: null },
}

const SITE_CARE_NAV_GROUPS: UiSidebarGroup[] = [
  {
    heading: 'Prospection',
    links: [
      { to: SITE_CARE_SECTION_PATH, label: SITE_CARE_HOME_LABEL, icon: 'i-lucide-house' },
      { to: SITE_CARE_SITES_PATH, label: SITE_CARE_TO_CONTACT_LABEL, icon: 'i-lucide-users' },
      { to: SITE_CARE_CONTACTED_PATH, label: SITE_CARE_CONTACTED_LABEL, icon: 'i-lucide-send' },
      { to: SITE_CARE_ASSISTANT_PATH, label: MODULE_ASSISTANT_LABEL, icon: MODULE_ASSISTANT_ICON },
      { to: '/dashboard/emails', label: 'Suivi des emails', icon: 'i-lucide-mail' },
    ],
  },
  {
    heading: 'Clients',
    links: [{ to: SITE_CARE_CARE_PLANS_PATH, label: 'Clients en suivi', icon: 'i-lucide-repeat' }],
  },
]

export const SITE_CARE_DASHBOARD_MODULE: DashboardModuleDefinition = {
  key: SITE_CARE_MODULE_KEY,
  label: 'Entretien de sites',
  icon: 'i-lucide-shield-check',
  home: SITE_CARE_SECTION_PATH,
  primaryCta: { label: 'Trouver des prospects', to: SITE_CARE_SEARCH_PATH, icon: 'i-lucide-search' },
  tabBarMainAction: { label: MODULE_ASSISTANT_LABEL, to: SITE_CARE_ASSISTANT_PATH, icon: MODULE_ASSISTANT_ICON },
  navGroups: SITE_CARE_NAV_GROUPS,
  activityCategoryLabels: { 'site-care': 'Entretien de sites' },
}
