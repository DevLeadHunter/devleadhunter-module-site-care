<template>
  <div class="app-screen">
    <h1 class="app-screen-title">{{ SITE_CARE_CONTACTED_LABEL }}</h1>

    <UiLoader v-if="contacted === null && isLoadingContacted" label="Chargement…" />

    <SiteCareLoadFailure v-else-if="contacted === null" message="La liste ne se charge pas" @retry="loadContacted" />

    <p v-else-if="contacted.groups.length === 0" class="app-screen-sub py-10 text-center">
      {{ contacted.empty_label ?? 'Aucun mail parti pour l’instant' }}
    </p>

    <template v-else>
      <template v-for="group in contacted.groups" :key="group.key">
        <h2 class="app-screen-label">{{ group.label }}</h2>
        <UiRecordRowGroup>
          <UiRecordRow
            v-for="row in resolveShownRows(group)"
            :key="row.id"
            :title="row.business_name"
            :fact="row.fact"
            :to="`${SITE_CARE_CONTACTED_PATH}/${row.id}`"
          />
          <template v-if="group.more_label !== null && !isGroupOpen(group.key)" #footer>
            <button
              type="button"
              class="flex min-h-12 w-full cursor-pointer items-center justify-center border-t border-[var(--app-line)] px-5 text-[0.9375rem] text-[var(--app-ink-soft)] transition-colors hover:bg-[var(--app-surface-2)] hover:text-[var(--app-ink)]"
              @click="openGroup(group.key)"
            >
              {{ group.more_label }}
            </button>
          </template>
        </UiRecordRowGroup>
      </template>
    </template>
  </div>
</template>

<script lang="ts" setup>
import type { Ref } from 'vue'
import type {
  SiteCareContacted,
  SiteCareContactedGroup,
  SiteCareContactedGroupKey,
  SiteCareSiteRow,
} from '../../../../types/SiteCareSiteLists'
import { onMounted, ref } from 'vue'
import {
  SITE_CARE_CONTACTED_LABEL,
  SITE_CARE_CONTACTED_PAGE_STATE_KEY,
  SITE_CARE_CONTACTED_PATH,
  SITE_CARE_OPEN_CONTACTED_GROUPS_STATE_KEY,
} from '../../../../constants/siteCareModule'
import { SiteCareService } from '../../../../services/siteCareService'

definePageMeta({ layout: 'dashboard', middleware: ['auth', 'site-care-module'] })

useSeoMeta({ title: 'Contactés · Entretien de sites · DevLeadHunter' })

const contacted: Ref<SiteCareContacted | null> = useState(
  SITE_CARE_CONTACTED_PAGE_STATE_KEY,
  (): SiteCareContacted | null => null,
)
const openGroupKeys: Ref<SiteCareContactedGroupKey[]> = useState(
  SITE_CARE_OPEN_CONTACTED_GROUPS_STATE_KEY,
  (): SiteCareContactedGroupKey[] => [],
)
const isLoadingContacted: Ref<boolean> = ref(true)

/**
 * Whether every line of a group shows.
 * @param groupKey - The group.
 * @returns True once its other lines were asked for.
 */
function isGroupOpen(groupKey: SiteCareContactedGroupKey): boolean {
  return openGroupKeys.value.includes(groupKey)
}

/**
 * The lines of a group that show: the first ones, or all of them once the others were asked for.
 * @param group - The group.
 * @returns Its lines to show.
 */
function resolveShownRows(group: SiteCareContactedGroup): SiteCareSiteRow[] {
  return isGroupOpen(group.key) ? group.rows : group.rows.slice(0, group.shown_count)
}

/**
 * Show every line of a group.
 * @param groupKey - The group.
 */
function openGroup(groupKey: SiteCareContactedGroupKey): void {
  openGroupKeys.value = [...openGroupKeys.value, groupKey]
}

/**
 * Read the contacted sites; a failure keeps what is shown.
 * @returns A promise resolved once the groups are shown, or the failure is.
 */
async function loadContacted(): Promise<void> {
  isLoadingContacted.value = true
  try {
    contacted.value = await SiteCareService.listContacted()
  } catch {
    // The groups already shown stay; an empty page says it did not load and offers to try again.
  } finally {
    isLoadingContacted.value = false
  }
}

onMounted(loadContacted)
</script>
