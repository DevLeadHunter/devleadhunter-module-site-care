<template>
  <SiteCareMailSeries
    :load-batch="loadWritingBatch"
    :state-key="SITE_CARE_ASSISTANT_SERIES_STATE_KEY"
    is-started-from-assistant
  />
</template>

<script lang="ts" setup>
import type { SiteCareSiteRow, SiteCareWritingBatch } from '../../../../types/SiteCareSiteLists'
import { SITE_CARE_ASSISTANT_SERIES_STATE_KEY } from '../../../../constants/siteCareMails'
import { SITE_CARE_WRITTEN_SITES_QUERY_NAME } from '../../../../constants/siteCareModule'
import { SiteCareService } from '../../../../services/siteCareService'
import { SiteCareRouteValues } from '../../../../utils/siteCareRouteValues'

definePageMeta({ layout: 'dashboard', middleware: ['auth', 'site-care-module'] })

useSeoMeta({ title: 'Écrire les mails · Entretien de sites · DevLeadHunter' })

const route: ReturnType<typeof useRoute> = useRoute()

/**
 * Read the sites the assistant prepared, the ones that can no longer be written to left out.
 * @returns The sites, in the order the assistant gave them.
 */
async function loadWritingBatch(): Promise<SiteCareSiteRow[]> {
  const siteIds: number[] = SiteCareRouteValues.readPositiveIntegers(route.query[SITE_CARE_WRITTEN_SITES_QUERY_NAME])

  if (siteIds.length === 0) {
    return []
  }
  const batch: SiteCareWritingBatch = await SiteCareService.getWritingBatchOfSites(siteIds)
  return batch.rows
}
</script>
