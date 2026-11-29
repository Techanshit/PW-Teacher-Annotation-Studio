export type AnnotationType =
  | 'equation'
  | 'text'
  | 'highlight'
  | 'underline'
  | 'arrow'
  | 'circle'
  | 'diagram';

export interface TranscriptSegment {
  start: number;
  end: number;
  text: string;
}

export interface AnnotationItem {
  id: string;
  type: AnnotationType;
  content: string;
  x: number;
  y: number;
  width?: number;
  height?: number;
  x2?: number | null;
  y2?: number | null;
  startTime: number;
  endTime: number;
  color: string;
  fontSize: number;
  strokeWidth: number;
  stepLabel?: string | null;
}

export interface ProcessResponse {
  job_id: string;
  image_url: string;
  audio_url: string;
  image_width: number;
  image_height: number;
  audio_duration: number;
  transcript: TranscriptSegment[];
  full_transcript: string;
  annotations: AnnotationItem[];
  layout_notes: string;
}

export interface ExportResponse {
  video_url: string;
  duration: number;
  file_size_bytes: number;
}
