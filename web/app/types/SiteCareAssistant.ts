import type { ModuleAssistantAnswer } from '~/types/ModuleAssistant'
import type { SiteCareSiteListItem } from './SiteCareSite'

/** A card of an answer of the assistant: one site, as the lists know it. */
export type SiteCareAssistantCard = SiteCareSiteListItem

/** An answer of the assistant about the owner's sites. */
export type SiteCareAssistantAnswer = ModuleAssistantAnswer<SiteCareAssistantCard>
