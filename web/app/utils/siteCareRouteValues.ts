import type { SiteCareBackDestination, SiteCareBackDestinationRule } from '../types/SiteCareBackLink'
import { ModuleNavigation } from '~/utils/moduleNavigation'
import { SITE_CARE_BACK_DESTINATION_RULES } from '../constants/siteCareModule'

/** What the module's pages read from their address and from the browser's history. */
export class SiteCareRouteValues {
  private constructor() {}

  /**
   * Read an identifier from a route value.
   * @param routeValue - The value as the router gives it.
   * @returns The identifier, null when the value is not a positive whole number.
   */
  static readPositiveInteger(routeValue: unknown): number | null {
    const parsedValue: number = Number(Array.isArray(routeValue) ? routeValue[0] : routeValue)
    return Number.isInteger(parsedValue) && parsedValue > 0 ? parsedValue : null
  }

  /**
   * Read a list of identifiers written `1,2,3` in a route value.
   * @param routeValue - The value as the router gives it.
   * @returns The identifiers, in their order, the unreadable ones left out.
   */
  static readPositiveIntegers(routeValue: unknown): number[] {
    const writtenValue: unknown = Array.isArray(routeValue) ? routeValue[0] : routeValue

    if (typeof writtenValue !== 'string') {
      return []
    }
    return writtenValue
      .split(',')
      .map((part: string): number | null => SiteCareRouteValues.readPositiveInteger(part))
      .filter((identifier: number | null): identifier is number => identifier !== null)
  }

  /**
   * Read a text from a route value.
   * @param routeValue - The value as the router gives it.
   * @returns The text, null when the address carries none.
   */
  static readText(routeValue: unknown): string | null {
    const writtenValue: unknown = Array.isArray(routeValue) ? routeValue[0] : routeValue
    return typeof writtenValue === 'string' && writtenValue !== '' ? writtenValue : null
  }

  /**
   * Read the page just left from the browser's history.
   * @param fallback - Where to lead when the page was opened straight from its address, or from an unknown page.
   * @param ownPathPrefix - The page's own section, left out so a page never leads back to its sibling.
   * @returns The page to go back to and its two names.
   */
  static readBackDestination(
    fallback: SiteCareBackDestination,
    ownPathPrefix: string | null = null,
  ): SiteCareBackDestination {
    const previousPath: unknown = window.history.state?.back

    if (typeof previousPath !== 'string') {
      return fallback
    }
    if (ownPathPrefix !== null && previousPath.startsWith(`${ownPathPrefix}/`)) {
      return fallback
    }
    const previousPathWithoutQuery: string = previousPath.split('?')[0] ?? previousPath
    const matchingRule: SiteCareBackDestinationRule | undefined = SITE_CARE_BACK_DESTINATION_RULES.find(
      (rule: SiteCareBackDestinationRule): boolean =>
        ModuleNavigation.isPathAtOrUnder(previousPathWithoutQuery, rule.pathPrefix),
    )
    return matchingRule === undefined
      ? fallback
      : {
          to: previousPath,
          label: matchingRule.label,
          returnLabel: matchingRule.returnLabel,
          shouldGoBackInHistory: true,
        }
  }
}
