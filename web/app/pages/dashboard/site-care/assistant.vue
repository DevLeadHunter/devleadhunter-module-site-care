<template>
  <UiModuleAssistantChat
    conversation-key="site-care"
    :load-home="SiteCareService.getAssistantHome"
    :ask-question="SiteCareService.askAssistant"
  >
    <template #card="{ card }">
      <SiteCareSitePreviewCard :site="card" />
    </template>
    <template #email-review="{ emailReview, exchangeId }">
      <SiteCareEmailReview :email-review="emailReview" :exchange-id="exchangeId" />
    </template>
  </UiModuleAssistantChat>
</template>

<script lang="ts" setup>
import { SiteCareService } from '../../../services/siteCareService'

definePageMeta({ layout: 'dashboard', middleware: ['auth', 'site-care-module'] })

useSeoMeta({ title: 'Assistant · Entretien de sites · DevLeadHunter' })
</script>
