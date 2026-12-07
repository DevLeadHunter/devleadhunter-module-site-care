<template>
  <SiteCareMailSeries :load-batch="loadWritingBatch" :state-key="SITE_CARE_LIST_SERIES_STATE_KEY" />
</template>

<script lang="ts" setup>
import type { SiteCareSiteRow, SiteCareWritingBatch } from '../../../../types/SiteCareSiteLists'
import { SITE_CARE_LIST_SERIES_STATE_KEY } from '../../../../constants/siteCareMails'
import {
  SITE_CARE_EVERY_ISSUE_KEY,
  SITE_CARE_ISSUE_QUERY_NAME,
  SITE_CARE_SEARCHED_WORDS_QUERY_NAME,
} from '../../../../constants/siteCareModule'
import { SiteCareService } from '../../../../services/siteCareService'
import { SiteCareRouteValues } from '../../../../utils/siteCareRouteValues'

definePageMeta({ layout: 'dashboard', middleware: ['auth', 'site-care-module'] })

useSeoMeta({ title: 'Écrire les mails · Entretien de sites · DevLeadHunter' })

const route: ReturnType<typeof useRoute> = useRoute()

/**
 * Read the sites of the list whose emails are written in a row: the most recent ones of its type of issue.
 * @returns The sites, in the order their emails are read.
 */
async function loadWritingBatch(): Promise<SiteCareSiteRow[]> {
  const batch: SiteCareWritingBatch = await SiteCareService.getWritingBatch(
    SiteCareRouteValues.readText(route.query[SITE_CARE_ISSUE_QUERY_NAME]) ?? SITE_CARE_EVERY_ISSUE_KEY,
    SiteCareRouteValues.readText(route.query[SITE_CARE_SEARCHED_WORDS_QUERY_NAME]),
  )
  return batch.rows
}
</script>
