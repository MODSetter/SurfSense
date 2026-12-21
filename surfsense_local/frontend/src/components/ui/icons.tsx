import * as React from "react"
import {
  Alert02Icon as Alert02IconData,
  AlertCircleIcon,
  AiEditingIcon as AiEditingIconData,
  AiImageEditIcon as AiImageEditIconData,
  AiSearchLinesIcon as AiSearchLinesIconData,
  ArrowDownIcon as ArrowDownIconData,
  ArrowDown02Icon as ArrowDown02IconData,
  ArrowExpand01Icon as ArrowExpand01IconData,
  ArrowLeftIcon as ArrowLeftIconData,
  ArrowRightIcon as ArrowRightIconData,
  ArrowRight02Icon as ArrowRight02IconData,
  ArrowUpRight01Icon as ArrowUpRight01IconData,
  ArrowUp02Icon as ArrowUp02IconData,
  ChartScatterIcon as ChartScatterIconData,
  AudioWaveformIcon as AudioWaveformIconData,
  BanIcon as BanIconData,
  BotIcon as BotIconData,
  Bug01Icon as Bug01IconData,
  CancelCircleHalfDotIcon as CancelCircleHalfDotIconData,
  Cards01Icon as Cards01IconData,
  ChartHistogramIcon as ChartHistogramIconData,
  Chat01Icon as Chat01IconData,
  ChatGptIcon as ChatGptIconData,
  ClaudeIcon as ClaudeIconData,
  CheckIcon as CheckIconData,
  CheckmarkBadge02Icon as CheckmarkBadge02IconData,
  CheckmarkCircle02Icon,
  ChevronDownIcon as ChevronDownIconData,
  CanvasIcon as CanvasIconData,
  ChevronLeftIcon as ChevronLeftIconData,
  ChevronRightIcon as ChevronRightIconData,
  Clock01Icon as Clock01IconData,
  CircleArrowUp02Icon as CircleArrowUp02IconData,
  ComputerEthernetIcon as ComputerEthernetIconData,
  Copy01Icon,
  CpuIcon as CpuIconData,
  HardDriveIcon as HardDriveIconData,
  CursorRemoveSelection02Icon as CursorRemoveSelection02IconData,
  Delete02Icon,
  Download01Icon as Download01IconData,
  DownloadCircle02Icon as DownloadCircle02IconData,
  DownloadIcon as DownloadIconData,
  DotIcon as DotIconData,
  Edit02Icon as Edit02IconData,
  EllipsisIcon as EllipsisIconData,
  EqualIcon as EqualIconData,
  File02Icon as File02IconData,
  Files02Icon as Files02IconData,
  FilePlusCornerIcon,
  FileIcon as FileIconData,
  FileTextIcon as FileTextIconData,
  FilterIcon as FilterIconData,
  Folder01Icon as Folder01IconData,
  FolderAddIcon as FolderAddIconData,
  FolderOpenIcon as FolderOpenIconData,
  FolderTransferIcon as FolderTransferIconData,
  FolderUploadIcon as FolderUploadIconData,
  GlobalSearchIcon as GlobalSearchIconData,
  Image01Icon as Image01IconData,
  InformationCircleIcon as InformationCircleIconData,
  GridViewIcon as GridViewIconData,
  HandIcon as HandIconData,
  LayoutGridIcon as LayoutGridIconData,
  LicenseIcon as LicenseIconData,
  LightbulbIcon as LightbulbIconData,
  Loading03Icon,
  LockPasswordIcon as LockPasswordIconData,
  Mic01Icon as Mic01IconData,
  Moon02Icon as Moon02IconData,
  NetworkIcon as NetworkIconData,
  NoteAddIcon as NoteAddIconData,
  NotebookTextIcon as NotebookTextIconData,
  PencilEdit02Icon as PencilEdit02IconData,
  Pdf01Icon as Pdf01IconData,
  PencilIcon as PencilIconData,
  PlayIcon as PlayIconData,
  Plug01Icon as Plug01IconData,
  PlusIcon as PlusIconData,
  PodcastIcon as PodcastIconData,
  Presentation02Icon as Presentation02IconData,
  Quiz02Icon as Quiz02IconData,
  RefreshCwIcon as RefreshCwIconData,
  Search01Icon,
  ServerIcon as ServerIconData,
  ServerOffIcon as ServerOffIconData,
  SquareLock02Icon as SquareLock02IconData,
  LayoutAlignLeftIcon as LayoutAlignLeftIconData,
  LayoutAlignRightIcon as LayoutAlignRightIconData,
  Settings02Icon,
  ShuffleIcon as ShuffleIconData,
  AiSparklesIcon as AiSparklesIconData,
  LibraryBigIcon as LibraryBigIconData,
  Shapes01Icon as Shapes01IconData,
  StarAward02Icon as StarAward02IconData,
  SquareDashedMousePointerIcon as SquareDashedMousePointerIconData,
  StopCircleIcon,
  Sun03Icon as Sun03IconData,
  Task01Icon as Task01IconData,
  ThoughtBubbleIcon as ThoughtBubbleIconData,
  UnplugIcon as UnplugIconData,
  Upload01Icon as Upload01IconData,
  Video01Icon as Video01IconData,
  ComputerIcon as ComputerIconData,
  ViewIcon as ViewIconData,
  ViewOffSlashIcon as ViewOffSlashIconData,
  WebDesign01Icon as WebDesign01IconData,
  XIcon as XIconData,
  Xls01Icon as Xls01IconData,
  YoutubeIcon as YoutubeIconData,
  ZoomInIcon as ZoomInIconData,
  ZoomOutIcon as ZoomOutIconData,
} from "@hugeicons/core-free-icons"
import { HugeiconsIcon } from "@hugeicons/react"

import { cn } from "@/lib/utils"

type IconData = React.ComponentProps<typeof HugeiconsIcon>["icon"]
type IconProps = Omit<
  React.ComponentProps<typeof HugeiconsIcon>,
  "icon" | "strokeWidth"
> & {
  strokeWidth?: React.SVGProps<SVGSVGElement>["strokeWidth"]
}

function createIcon(icon: IconData, defaultClassName?: string) {
  return React.forwardRef<SVGSVGElement, IconProps>(function Icon(
    { strokeWidth = 2, className, ...props },
    ref
  ) {
    const width =
      typeof strokeWidth === "number"
        ? strokeWidth
        : Number.parseFloat(strokeWidth) || 2
    return (
      <HugeiconsIcon
        ref={ref}
        icon={icon}
        strokeWidth={width}
        className={cn(defaultClassName, className)}
        {...props}
      />
    )
  })
}

export const Alert02Icon = createIcon(Alert02IconData)
export const AiEditingIcon = createIcon(AiEditingIconData)
export const AiImageEditIcon = createIcon(AiImageEditIconData)
export const AiSearchLinesIcon = createIcon(AiSearchLinesIconData)
export const ArrowDownIcon = createIcon(ArrowDownIconData)
export const ArrowDown02Icon = createIcon(ArrowDown02IconData)
export const ArrowExpand01Icon = createIcon(ArrowExpand01IconData)
export const ArrowLeftIcon = createIcon(ArrowLeftIconData)
export const ArrowRightIcon = createIcon(ArrowRightIconData)
export const ArrowRight02Icon = createIcon(ArrowRight02IconData)
export const ArrowUp02Icon = createIcon(ArrowUp02IconData)
export const BanIcon = createIcon(BanIconData)
export const BotIcon = createIcon(BotIconData)
export const BugIcon = createIcon(Bug01IconData)
export const CancelCircleHalfDotIcon = createIcon(CancelCircleHalfDotIconData)
export const Cards01Icon = createIcon(Cards01IconData)
export const ChartHistogramIcon = createIcon(ChartHistogramIconData)
export const Chat01Icon = createIcon(Chat01IconData)
export const ChatGptIcon = createIcon(ChatGptIconData)
export const ClaudeIcon = createIcon(ClaudeIconData)
export const CheckCircle2Icon = createIcon(CheckmarkCircle02Icon)
export const CheckIcon = createIcon(CheckIconData)
export const CheckmarkBadgeIcon = createIcon(CheckmarkBadge02IconData)
export const ChevronDownIcon = createIcon(ChevronDownIconData)
export const CanvasIcon = createIcon(CanvasIconData)
export const ChevronLeftIcon = createIcon(ChevronLeftIconData)
export const ChevronRightIcon = createIcon(ChevronRightIconData)
export const ClockIcon = createIcon(Clock01IconData)
export const CircleArrowUp02Icon = createIcon(CircleArrowUp02IconData)
export const ComputerEthernetIcon = createIcon(ComputerEthernetIconData)
export const CircleAlertIcon = createIcon(AlertCircleIcon)
export const CircleStopIcon = createIcon(StopCircleIcon)
export const CopyIcon = createIcon(Copy01Icon)
export const CpuIcon = createIcon(CpuIconData)
export const HardDriveIcon = createIcon(HardDriveIconData)
export const CursorRemoveSelection02Icon = createIcon(
  CursorRemoveSelection02IconData
)
export const Download01Icon = createIcon(Download01IconData)
export const DownloadIcon = createIcon(DownloadIconData)
export const DotIcon = createIcon(DotIconData)
export const Edit02Icon = createIcon(Edit02IconData)
export const EllipsisIcon = createIcon(EllipsisIconData)
export const EqualIcon = createIcon(EqualIconData)
export const File02Icon = createIcon(File02IconData)
export const Files02Icon = createIcon(Files02IconData)
export const FileIcon = createIcon(FileIconData)
export const FilePlus2Icon = createIcon(FilePlusCornerIcon)
export const FileTextIcon = createIcon(FileTextIconData)
export const FilterIcon = createIcon(FilterIconData)
export const Folder01Icon = createIcon(Folder01IconData)
export const FolderAddIcon = createIcon(FolderAddIconData)
export const FolderOpenIcon = createIcon(FolderOpenIconData)
export const FolderTransferIcon = createIcon(FolderTransferIconData)
export const FolderUploadIcon = createIcon(FolderUploadIconData)
export const GlobalSearchIcon = createIcon(GlobalSearchIconData)
export const Image01Icon = createIcon(Image01IconData)
export const AudioWaveformIcon = createIcon(AudioWaveformIconData)
export const PlayIcon = createIcon(PlayIconData)
export const InformationCircleIcon = createIcon(InformationCircleIconData)
export const LayoutGridIcon = createIcon(LayoutGridIconData)
export const GridViewIcon = createIcon(GridViewIconData)
export const HandIcon = createIcon(HandIconData)
export const LicenseIcon = createIcon(LicenseIconData)
export const ExternalLinkIcon = createIcon(ArrowUpRight01IconData)
export const LightbulbIcon = createIcon(LightbulbIconData)
export const Loader2Icon = createIcon(Loading03Icon)
export const LockPasswordIcon = createIcon(LockPasswordIconData)
export const Mic01Icon = createIcon(Mic01IconData)
export const MoonIcon = createIcon(Moon02IconData)
export const NetworkIcon = createIcon(NetworkIconData, "rotate-90")
export const NoteAddIcon = createIcon(NoteAddIconData)
export const NotebookTextIcon = createIcon(NotebookTextIconData)
export const PencilEdit02Icon = createIcon(PencilEdit02IconData)
export const Pdf01Icon = createIcon(Pdf01IconData)
export const PencilIcon = createIcon(PencilIconData)
export const PlugIcon = createIcon(Plug01IconData)
export const PlusIcon = createIcon(PlusIconData)
export const PodcastIcon = createIcon(PodcastIconData)
export const Presentation02Icon = createIcon(Presentation02IconData)
export const Quiz02Icon = createIcon(Quiz02IconData)
export const RefreshCwIcon = createIcon(RefreshCwIconData)
export const SearchIcon = createIcon(Search01Icon)
// Points in a space, nearby meaning similar: what an embedding is.
export const EmbeddingIcon = createIcon(ChartScatterIconData)
export const ServerIcon = createIcon(ServerIconData)
export const ServerOffIcon = createIcon(ServerOffIconData)
export const DownloadCircle02Icon = createIcon(DownloadCircle02IconData)
export const LockIcon = createIcon(SquareLock02IconData)
export const LayoutAlignLeftIcon = createIcon(LayoutAlignLeftIconData)
export const LayoutAlignRightIcon = createIcon(LayoutAlignRightIconData)
export const Settings2Icon = createIcon(Settings02Icon)
export const ShuffleIcon = createIcon(ShuffleIconData)
export const AiSparklesIcon = createIcon(AiSparklesIconData)
export const LibraryBigIcon = createIcon(LibraryBigIconData)
export const Shapes01Icon = createIcon(Shapes01IconData)
export const StarAward02Icon = createIcon(StarAward02IconData)
export const SunIcon = createIcon(Sun03IconData)
// Jobs: the same icon the docs show beside Jobs.
export const Task01Icon = createIcon(Task01IconData)
export const UnplugIcon = createIcon(UnplugIconData)
export const Upload01Icon = createIcon(Upload01IconData)
export const Video01Icon = createIcon(Video01IconData)
export const ComputerIcon = createIcon(ComputerIconData)
export const SquareDashedMousePointerIcon = createIcon(
  SquareDashedMousePointerIconData
)
export const ThoughtBubbleIcon = createIcon(ThoughtBubbleIconData)
export const Trash2Icon = createIcon(Delete02Icon)
export const ViewIcon = createIcon(ViewIconData)
export const ViewOffIcon = createIcon(ViewOffSlashIconData)
export const WebDesign01Icon = createIcon(WebDesign01IconData)
export const XIcon = createIcon(XIconData)
export const Xls01Icon = createIcon(Xls01IconData)
export const YoutubeIcon = createIcon(YoutubeIconData)
export const ZoomInIcon = createIcon(ZoomInIconData)
export const ZoomOutIcon = createIcon(ZoomOutIconData)

// Studio's picture types, drawn for their cards rather than taken from the icon set.
export { ImageTypeIcon, InfographicTypeIcon } from "./picture-type-icons"
// The kinds of comic Studio draws, drawn for their cards in the same way.
export {
  BandeDessineeIcon,
  ComicStripIcon,
  GraphicNovelIcon,
  MangaIcon,
  ManhuaIcon,
  PictureBookIcon,
  StoryboardIcon,
  WebtoonIcon,
  WesternComicIcon,
  YonkomaIcon,
} from "./comic-kind-icons"
