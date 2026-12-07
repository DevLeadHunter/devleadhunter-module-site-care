import type { SiteCareMailSeriesOutcome } from '../types/SiteCareMailSeries'
import type { SiteCareMailKind } from '../types/SiteCareSite'

/** The sentences that say what became of emails read again: one wording for a sheet, a series and the assistant. */
export class SiteCareMailWording {
  /** The question offered once emails left; the assistant knows it (`OPENED_QUESTION` in the API). */
  static readonly OPENED_MAILS_QUESTION: string = 'Qui a ouvert son mail ?'

  private constructor() {}

  /**
   * How many emails of a series were kept.
   * @param validatedCount - The emails validated.
   * @returns « 4 mails validés », « 1 mail validé » or « Aucun mail validé ».
   */
  static buildValidatedCountLabel(validatedCount: number): string {
    if (validatedCount === 0) {
      return 'Aucun mail validé'
    }
    return validatedCount > 1 ? `${validatedCount} mails validés` : '1 mail validé'
  }

  /**
   * What a series did, as its last screen says it.
   * @param outcome - How many emails left, and the time they were planned for.
   * @returns « 4 mails programmés pour mardi 8 décembre à 9 h », « 1 mail envoyé », « Aucun mail n’est parti ».
   */
  static buildSeriesOutcomeLabel(outcome: SiteCareMailSeriesOutcome): string {
    if (outcome.sentCount === 0) {
      return 'Aucun mail n’est parti'
    }
    const plural: string = outcome.sentCount > 1 ? 's' : ''
    const mails: string = `${outcome.sentCount} mail${plural}`
    return outcome.scheduledLabel === null
      ? `${mails} envoyé${plural}`
      : `${mails} programmé${plural} pour ${outcome.scheduledLabel}`
  }

  /**
   * What one email of a sheet became.
   * @param mailKind - The first email, or the follow-up.
   * @param scheduledLabel - The time it was planned for, null when it left at once.
   * @returns « Mail envoyé », « Relance programmée pour mardi 8 décembre à 9 h ».
   */
  static buildSheetOutcomeLabel(mailKind: SiteCareMailKind, scheduledLabel: string | null): string {
    if (mailKind === 'followup') {
      return scheduledLabel === null ? 'Relance envoyée' : `Relance programmée pour ${scheduledLabel}`
    }
    return scheduledLabel === null ? 'Mail envoyé' : `Mail programmé pour ${scheduledLabel}`
  }

  /**
   * What the owner asked the assistant by starting a series from its answer.
   * @param readMailCount - The sites of the series.
   * @returns « Écris les mails de ces 10 sites », « Écris le mail de ce site ».
   */
  static buildAssistantRequest(readMailCount: number): string {
    return readMailCount > 1 ? `Écris les mails de ces ${readMailCount} sites` : 'Écris le mail de ce site'
  }

  /**
   * What the conversation keeps of a series once its emails left.
   * @param outcome - How many emails left, and the time they were planned for.
   * @returns « C’est fait : 10 mails relus et programmés pour mardi 8 décembre à 9 h. »
   */
  static buildAssistantReport(outcome: SiteCareMailSeriesOutcome): string {
    const plural: string = outcome.sentCount > 1 ? 's' : ''
    const mails: string = `${outcome.sentCount} mail${plural} relu${plural}`
    return outcome.scheduledLabel === null
      ? `C’est fait : ${mails} et envoyé${plural}.`
      : `C’est fait : ${mails} et programmé${plural} pour ${outcome.scheduledLabel}.`
  }
}
