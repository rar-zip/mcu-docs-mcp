export type Lang = "en" | "zh";

export interface TocEntry {
  level: number;
  title: string;
  section_num: string;
  section_title: string;
  breadcrumb: string;
  page: number;
}

export interface PageLine {
  line_no: number;
  section_num: string;
  section_title: string;
  breadcrumb: string;
  text: string;
  nx0: number;
  ny0: number;
  nw: number;
  nh: number;
}

export interface HighlightBox {
  line_no: number;
  nx0: number;
  ny0: number;
  nw: number;
  nh: number;
  text: string;
  section_num: string;
  section_title: string;
}

export interface SelectedRegion {
  nx0: number;
  ny0: number;
  nw: number;
  nh: number;
  lines: PageLine[];
}

export interface SearchHit {
  doc_id: string;
  page: number;
  line_no: number;
  line_end?: number;
  citation: string;
  text: string;
}

export interface DocSummary {
  doc_id: string;
  title: string;
  page_count: number;
}

export interface ViewerState {
  doc_id: string;
  doc_title: string;
  page: number;
  page_count: number;
  dpi?: number;
  width_px: number;
  height_px: number;
  image_data_url: string;
  toc: TocEntry[];
  toc_truncated?: boolean;
  highlights: HighlightBox[];
  lines: PageLine[];
  docs?: DocSummary[];
  hits?: SearchHit[];
  banner_title?: string;
  banner_subtitle?: string;
  banner_severity?: string;
  query?: string;
  lang?: Lang;
}

export interface PanSession {
  vp: HTMLElement;
  pointerId: number;
  startX: number;
  startY: number;
  startScrollLeft: number;
  startScrollTop: number;
  moved: boolean;
}
