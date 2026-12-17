<template>
  <div class="app-screen">
    <div class="contents @4xl:flex @4xl:flex-wrap @4xl:items-center @4xl:gap-3">
      <div class="flex min-h-11 items-center justify-between gap-4 @4xl:mr-auto">
        <h1 class="app-screen-title">{{ SITE_CARE_TO_CONTACT_LABEL }}</h1>
        <button
          type="button"
          class="-mr-2 flex size-11 cursor-pointer items-center justify-center rounded-full text-[var(--app-ink)] hover:bg-[var(--app-surface-2)] @4xl:hidden"
          aria-label="Chercher un nom, une ville ou un numéro"
          :aria-expanded="isSearchOpen"
          @click="toggleSearch"
        >
          <UIcon name="i-lucide-search" class="size-5" aria-hidden="true" />
        </button>
      </div>

      <label
        class="h-12 items-center gap-2.5 rounded-full border border-[var(--app-line)] bg-[var(--app-surface)] px-4 focus-within:border-[var(--app-ink-soft)] @4xl:order-1 @4xl:flex @4xl:h-10 @4xl:w-60 pointer-coarse:min-h-11"
        :class="isSearchOpen ? 'flex' : 'hidden'"
      >
        <span class="sr-only">Chercher un site</span>
        <UIcon name="i-lucide-search" class="size-4 shrink-0 text-[var(--app-ink-soft)]" aria-hidden="true" />
        <input
          ref="searchField"
          v-model="searchedWords"
          type="search"
          enterkeyhint="search"
          autocomplete="off"
          placeholder="Nom, numéro ou PHP 8.2"
          class="h-full min-w-0 flex-1 border-0 bg-transparent text-base text-[var(--app-ink)] outline-none placeholder:text-[var(--app-ink-soft)] @4xl:text-sm"
          @focus="isSearchOpen = true"
        />
      </label>

      <label v-if="toContact !== null" class="relative block @4xl:order-1 @4xl:w-60">
        <span class="sr-only">Type de souci</span>
        <select
          v-model="issue"
          class="h-13 w-full cursor-pointer appearance-none rounded-full border border-[var(--app-line)] bg-[var(--app-surface)] pr-12 pl-5 text-base font-semibold text-[var(--app-ink)] outline-none focus-visible:border-[var(--app-ink-soft)] @4xl:h-10 @4xl:pl-4 @4xl:text-sm pointer-coarse:min-h-11"
        >
          <option v-for="option in toContact.main_issues" :key="option.key" :value="option.key">
            {{ option.label }}
          </option>
          <optgroup :label="toContact.precise_issues_label">
            <option v-for="option in toContact.precise_issues" :key="option.key" :value="option.key">
              {{ option.label }}
            </option>
          </optgroup>
        </select>
        <UIcon
          name="i-lucide-chevron-down"
          class="pointer-events-none absolute top-1/2 right-5 size-5 -translate-y-1/2 text-[var(--app-ink-soft)] @4xl:right-4 @4xl:size-4"
          aria-hidden="true"
        />
      </label>

      <NuxtLink
        v-if="toContact !== null && toContact.writing_label !== null && typedWords === null"
        :to="writingDestination"
        class="app-btn-primary app-btn-lg"
      >
        {{ toContact.writing_label }}
      </NuxtLink>
    </div>

    <UiLoader v-if="toContact === null && isLoadingRows" label="Chargement…" />

    <SiteCareLoadFailure v-else-if="toContact === null" message="La liste ne se charge pas" @retry="loadFirstPage" />

    <template v-else>
      <p v-if="rows.length === 0" class="app-screen-sub py-10 text-center">
        {{ toContact.empty_label ?? 'Aucun site' }}
      </p>

      <template v-for="day in foundDays" :key="day.label">
        <h2 class="app-screen-label">{{ day.label }}</h2>
        <UiRecordRowGroup>
          <UiRecordRow
            v-for="row in day.rows"
            :key="row.id"
            :title="row.business_name"
            :fact="row.fact"
            :to="`${SITE_CARE_SITES_PATH}/${row.id}`"
          />
        </UiRecordRowGroup>
      </template>

      <button
        v-if="rows.length < toContact.matching_count"
        type="button"
        class="app-btn-secondary app-btn-lg @4xl:self-center"
        :disabled="isLoadingRows"
        @click="loadNextPage"
      >
        Afficher plus
      </button>
    </template>
  </div>
</template>

<script lang="ts" setup>
import type { ComputedRef, Ref } from 'vue'
import type { RouteLocationRaw } from 'vue-router'
import type {
  SiteCareFoundDay,
  SiteCareFoundSiteRow,
  SiteCareToContact,
  SiteCareToContactKeptList,
} from '../../../../types/SiteCareSiteLists'
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import {
  SITE_CARE_EVERY_ISSUE_KEY,
  SITE_CARE_ISSUE_QUERY_NAME,
  SITE_CARE_SEARCH_DELAY_MILLISECONDS,
  SITE_CARE_SEARCHED_WORDS_QUERY_NAME,
  SITE_CARE_SITES_PATH,
  SITE_CARE_SITES_WRITING_PATH,
  SITE_CARE_TO_CONTACT_LABEL,
  SITE_CARE_TO_CONTACT_PAGE_SIZE,
  SITE_CARE_TO_CONTACT_PAGE_STATE_KEY,
} from '../../../../constants/siteCareModule'
import { SiteCareService } from '../../../../services/siteCareService'
import { SiteCareRouteValues } from '../../../../utils/siteCareRouteValues'

definePageMeta({ layout: 'dashboard', middleware: ['auth', 'site-care-module'] })

useSeoMeta({ title: 'À contacter · Entretien de sites · DevLeadHunter' })

const route: ReturnType<typeof useRoute> = useRoute()
const router: ReturnType<typeof useRouter> = useRouter()

const MAXIMUM_ROWS_READ_AT_ONCE: number = 200

let searchTimer: ReturnType<typeof setTimeout> | null = null
let lastRequestNumber: number = 0

const keptList: Ref<SiteCareToContactKeptList> = useState(
  SITE_CARE_TO_CONTACT_PAGE_STATE_KEY,
  (): SiteCareToContactKeptList => ({ issue: SITE_CARE_EVERY_ISSUE_KEY, searchedWords: '', toContact: null, rows: [] }),
)
const isLoadingRows: Ref<boolean> = ref(true)
const issue: Ref<string> = ref(
  SiteCareRouteValues.readText(route.query[SITE_CARE_ISSUE_QUERY_NAME]) ?? SITE_CARE_EVERY_ISSUE_KEY,
)
const searchedWords: Ref<string> = ref(
  SiteCareRouteValues.readText(route.query[SITE_CARE_SEARCHED_WORDS_QUERY_NAME]) ?? '',
)
const isSearchOpen: Ref<boolean> = ref(searchedWords.value !== '')
const searchField: Ref<HTMLInputElement | null> = ref(null)

if (keptList.value.issue !== issue.value || keptList.value.searchedWords !== searchedWords.value.trim()) {
  keptList.value = { issue: issue.value, searchedWords: searchedWords.value.trim(), toContact: null, rows: [] }
}

const toContact: ComputedRef<SiteCareToContact | null> = computed(
  (): SiteCareToContact | null => keptList.value.toContact,
)

const rows: ComputedRef<SiteCareFoundSiteRow[]> = computed((): SiteCareFoundSiteRow[] => keptList.value.rows)

const typedWords: ComputedRef<string | null> = computed((): string | null => {
  const words: string = searchedWords.value.trim()
  return words === '' ? null : words
})

const foundDays: ComputedRef<SiteCareFoundDay[]> = computed((): SiteCareFoundDay[] => {
  const days: SiteCareFoundDay[] = []
  for (const row of rows.value) {
    const lastDay: SiteCareFoundDay | undefined = days[days.length - 1]

    if (lastDay !== undefined && lastDay.label === row.day_label) {
      lastDay.rows.push(row)
    } else {
      days.push({ label: row.day_label, rows: [row] })
    }
  }
  return days
})

const writingDestination: ComputedRef<RouteLocationRaw> = computed(
  (): RouteLocationRaw => ({
    path: SITE_CARE_SITES_WRITING_PATH,
    query: { [SITE_CARE_ISSUE_QUERY_NAME]: issue.value },
  }),
)

/**
 * Read rows for the type of issue and the words shown.
 * @param offset - How many rows are already shown; zero replaces them.
 * @param limit - How many rows to read.
 * @returns A promise resolved once the rows are shown; a failure keeps what is shown.
 */
async function loadRows(offset: number, limit: number = SITE_CARE_TO_CONTACT_PAGE_SIZE): Promise<void> {
  const requestNumber: number = ++lastRequestNumber
  const readIssue: string = issue.value
  const readWords: string | null = typedWords.value
  isLoadingRows.value = true
  try {
    const page: SiteCareToContact = await SiteCareService.listToContact({
      issue: readIssue,
      q: readWords,
      limit,
      offset,
    })

    if (requestNumber !== lastRequestNumber) {
      return
    }
    keptList.value = {
      issue: readIssue,
      searchedWords: readWords ?? '',
      toContact: page,
      rows: offset === 0 ? page.rows : [...keptList.value.rows, ...page.rows],
    }
  } catch {
    // The rows already shown stay; an empty page says it did not load and offers to try again.
  } finally {
    if (requestNumber === lastRequestNumber) {
      isLoadingRows.value = false
    }
  }
}

/**
 * Read the list from its first row.
 * @returns A promise resolved once the rows are shown.
 */
async function loadFirstPage(): Promise<void> {
  await loadRows(0)
}

/**
 * Read again the lines kept from the last visit, as many as were shown, so the ones written to since leave.
 * @returns A promise resolved once the lines are read again.
 */
async function refreshKeptRows(): Promise<void> {
  await loadRows(
    0,
    Math.min(Math.max(keptList.value.rows.length, SITE_CARE_TO_CONTACT_PAGE_SIZE), MAXIMUM_ROWS_READ_AT_ONCE),
  )
}

/**
 * Read the rows that follow the ones shown.
 * @returns A promise resolved once the rows are added.
 */
async function loadNextPage(): Promise<void> {
  await loadRows(rows.value.length)
}

/** Keep the type of issue and the words in the address, so coming back from a sheet shows the same list. */
function keepChoicesInAddress(): void {
  router.replace({
    query: {
      ...(issue.value === SITE_CARE_EVERY_ISSUE_KEY ? {} : { [SITE_CARE_ISSUE_QUERY_NAME]: issue.value }),
      ...(typedWords.value === null ? {} : { [SITE_CARE_SEARCHED_WORDS_QUERY_NAME]: typedWords.value }),
    },
  })
}

/** Open the search field with the keyboard on it, or close it and forget its words. */
function toggleSearch(): void {
  isSearchOpen.value = !isSearchOpen.value
  if (!isSearchOpen.value) {
    searchedWords.value = ''
    searchField.value?.blur()
    return
  }
  nextTick((): void => searchField.value?.focus())
}

/** Forget the search that waits for the typing to pause. */
function cancelWaitingSearch(): void {
  if (searchTimer !== null) {
    clearTimeout(searchTimer)
    searchTimer = null
  }
}

watch(issue, (): void => {
  keepChoicesInAddress()
  loadFirstPage()
})

watch(typedWords, (): void => {
  cancelWaitingSearch()
  searchTimer = setTimeout((): void => {
    keepChoicesInAddress()
    loadFirstPage()
  }, SITE_CARE_SEARCH_DELAY_MILLISECONDS)
})

onMounted(refreshKeptRows)

onBeforeUnmount(cancelWaitingSearch)
</script>
