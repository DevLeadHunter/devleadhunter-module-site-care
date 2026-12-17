import type { CommandPaletteModuleRecord } from '~/types/UiCommandPalette'
import type { SiteCareSiteMatch, SiteCareSiteMatchesResponse } from '../types/SiteCareSite'
import { CommandPaletteSearchRegistry } from '~/utils/commandPaletteSearchRegistry'
import { DashboardModuleRegistry } from '~/utils/dashboardModuleRegistry'
import { PhoneNumberSearch } from '~/utils/phoneNumberSearch'
import { SettingsNavRegistry } from '~/utils/settingsNavRegistry'
import {
  SITE_CARE_CONTACTED_PATH,
  SITE_CARE_DASHBOARD_MODULE,
  SITE_CARE_MODULE_KEY,
  SITE_CARE_SETTINGS_PATH,
  SITE_CARE_SITES_PATH,
} from '../constants/siteCareModule'
import { SiteCareService } from '../services/siteCareService'

/**
 * Find the sites matching what was typed in the search (Ctrl K), as rows opening their sheet.
 * @param searchedText - The words or the number typed.
 * @returns One row per site, with its number beside it when a number was typed and its city otherwise.
 */
async function findSiteRecords(searchedText: string): Promise<CommandPaletteModuleRecord[]> {
  const response: SiteCareSiteMatchesResponse = await SiteCareService.listMatchingSites(searchedText)
  const isPhoneNumberSearch: boolean = PhoneNumberSearch.parseQuery(searchedText) !== null
  return response.sites.map(
    (site: SiteCareSiteMatch): CommandPaletteModuleRecord => ({
      id: `site-care-site-${site.id}`,
      label: site.business_name,
      icon: 'i-lucide-globe',
      meta: (isPhoneNumberSearch && site.phone ? site.phone : site.city) ?? undefined,
      to: `${site.is_contacted ? SITE_CARE_CONTACTED_PATH : SITE_CARE_SITES_PATH}/${site.id}`,
    }),
  )
}

/** Plugs site care into the core's registries: the module switcher, the settings menu and the search (Ctrl K). */
export default defineNuxtPlugin((): void => {
  DashboardModuleRegistry.register(SITE_CARE_DASHBOARD_MODULE)

  SettingsNavRegistry.register({
    moduleKey: SITE_CARE_MODULE_KEY,
    groupHeading: 'Compte',
    entry: { to: SITE_CARE_SETTINGS_PATH, label: 'Entretien de sites', icon: 'i-lucide-shield-check' },
  })

  CommandPaletteSearchRegistry.register({
    moduleKey: SITE_CARE_MODULE_KEY,
    heading: 'Sites',
    findRecords: findSiteRecords,
  })
})
