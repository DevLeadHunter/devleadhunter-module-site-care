<template>
  <UiModuleAssistantChat
    :conversation-key="SITE_CARE_ASSISTANT_CONVERSATION_KEY"
    :load-home="SiteCareService.getAssistantHome"
    :ask-question="SiteCareService.askAssistant"
  />
</template>

<script lang="ts" setup>
import { SITE_CARE_ASSISTANT_CONVERSATION_KEY } from '../../../../constants/siteCareModule'
import { SiteCareService } from '../../../../services/siteCareService'

definePageMeta({ layout: 'dashboard', middleware: ['auth', 'site-care-module'] })

useSeoMeta({ title: 'Assistant · Entretien de sites · DevLeadHunter' })
</script>
