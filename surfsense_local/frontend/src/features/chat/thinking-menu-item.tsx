import { useState } from "react"

import {
  DropdownMenuItem,
  DropdownMenuRadioGroup,
  DropdownMenuRadioItem,
  DropdownMenuSub,
  DropdownMenuSubContent,
  DropdownMenuSubTrigger,
} from "@/components/ui/dropdown-menu"
import { ThoughtBubbleIcon } from "@/components/ui/icons"
import { Switch } from "@/components/ui/switch"
import type { ModelSelection } from "@/features/models/selection/api"
import { intl } from "@/i18n/intl"

import { HINTED_ROW_CLASS, HintedLabel, MenuItemHint } from "./menu-item-hint"
import {
  canSkipThinking,
  effortValues,
  readReasoningChoice,
  readThinkingOn,
  writeReasoningChoice,
  writeThinkingOn,
} from "./thinking-preference"

const MODEL_DEFAULT_CHOICE = "unset"
const EFFORT_CHOICE_PREFIX = "effort:"

/**
 * Whether the next answers think first. Read from storage when a message is
 * sent, so this only shows and changes the preference.
 */
export function ThinkingMenuItem({
  model,
}: {
  model: ModelSelection
}) {
  const efforts = effortValues(model)
  if (efforts.length > 0) {
    return <ReasoningSubmenu model={model} efforts={efforts} />
  }
  return <ThinkingSwitch canSkip={canSkipThinking(model)} />
}

function ThinkingSwitch({ canSkip }: { canSkip: boolean }) {
  const [stored, setStored] = useState(readThinkingOn)
  const on = stored || !canSkip
  const toggle = () => {
    writeThinkingOn(!on)
    setStored(!on)
  }

  const hint = !canSkip
    ? intl.formatMessage({
        id: "chat_composer_thinking_unavailable_tooltip",
        defaultMessage: "Only a local model can answer without thinking",
      })
    : on
      ? intl.formatMessage({
          id: "chat_composer_thinking_on_tooltip",
          defaultMessage: "Thinks before answering",
        })
      : intl.formatMessage({
          id: "chat_composer_thinking_off_tooltip",
          defaultMessage: "Answers sooner, without thinking",
        })

  return (
    <MenuItemHint hint={hint}>
      {/* Stays open on click, so the switch is seen to move. */}
      <DropdownMenuItem
        role="menuitemcheckbox"
        aria-checked={on}
        closeOnClick={false}
        disabled={!canSkip}
        className={HINTED_ROW_CLASS}
        onClick={toggle}
      >
        <ThoughtBubbleIcon />
        <HintedLabel
          label={intl.formatMessage({
            id: "chat_composer_thinking_label",
            defaultMessage: "Thinking",
          })}
          hint={hint}
        />
        {/* Drawn only: the row is the control, and a second one would nest. */}
        <Switch
          size="sm"
          checked={on}
          tabIndex={-1}
          aria-hidden
          className="pointer-events-none"
        />
      </DropdownMenuItem>
    </MenuItemHint>
  )
}

function ReasoningSubmenu({
  model,
  efforts,
}: {
  model: ModelSelection
  efforts: string[]
}) {
  const [choice, setChoice] = useState(() => readReasoningChoice(model))
  const current = choice?.kind === "effort" ? choice.value : null
  const hint = intl.formatMessage({
    id: "chat_composer_reasoning_choose_tooltip",
    defaultMessage: "Choose how much this model thinks",
  })
  const currentLabel = current ? effortLabel(current) : defaultLabel()
  const choose = (value: string) => {
    const next = value.startsWith(EFFORT_CHOICE_PREFIX)
      ? {
          kind: "effort" as const,
          value: value.slice(EFFORT_CHOICE_PREFIX.length),
        }
      : null
    writeReasoningChoice(model, next)
    setChoice(next)
  }

  return (
    <DropdownMenuSub>
      <MenuItemHint hint={hint}>
        <DropdownMenuSubTrigger className={HINTED_ROW_CLASS}>
          <ThoughtBubbleIcon />
          <HintedLabel
            label={intl.formatMessage({
              id: "chat_composer_thinking_label",
              defaultMessage: "Thinking",
            })}
            hint={hint}
          />
          <span className="ml-auto truncate text-xs text-muted-foreground">
            {currentLabel}
          </span>
        </DropdownMenuSubTrigger>
      </MenuItemHint>
      <DropdownMenuSubContent className="w-44">
        <DropdownMenuRadioGroup
          value={
            current === null
              ? MODEL_DEFAULT_CHOICE
              : `${EFFORT_CHOICE_PREFIX}${current}`
          }
          onValueChange={choose}
        >
          <DropdownMenuRadioItem value={MODEL_DEFAULT_CHOICE} closeOnClick>
            {defaultLabel()}
          </DropdownMenuRadioItem>
          {efforts.map((effort) => (
            <DropdownMenuRadioItem
              key={effort}
              value={`${EFFORT_CHOICE_PREFIX}${effort}`}
              closeOnClick
            >
              {effortLabel(effort)}
            </DropdownMenuRadioItem>
          ))}
        </DropdownMenuRadioGroup>
      </DropdownMenuSubContent>
    </DropdownMenuSub>
  )
}

function defaultLabel() {
  return intl.formatMessage({
    id: "chat_composer_reasoning_default_label",
    defaultMessage: "Model default",
  })
}

function effortLabel(value: string) {
  return intl.formatMessage(
    {
      id: "chat_composer_reasoning_level_label",
      defaultMessage:
        "{level, select, default {Default} none {Off} minimal {Minimal} low {Low} medium {Medium} high {High} xhigh {Extra High} max {Max} ultra {Ultra} ultrathink {Ultra} other {{level}}}",
    },
    { level: value }
  )
}
