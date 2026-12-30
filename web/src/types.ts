export type Segment = 'mkd' | 'izhs' | 'msb' | 'prom';
export type PredictedType =
  | 'normal'
  | 'mining'
  | 'magnet'
  | 'nabros'
  | 'meter_fault'
  | 'other_anomaly';
export type Priority = 'urgent_1_2d' | 'planned_3d' | 'recalc' | 'monitor';

export interface TopFactor {
  feature: string;
  label_ru: string;
  shap: number | null;
  value: number | string | null;
}

export interface Consumer {
  id: string;
  tp_id: string;
  feeder_id: number;
  segment: Segment;
  name: string;
  address: string;
  phases: number;
  phase_line: string;
  voltage_kv: number;
  contract_kw: number;
  meter_model: string;
  poll_freq_days: number;
  risk_score: number;
  ml_prob: number;
  iso_score: number;
  predicted_type: PredictedType;
  priority: Priority;
  monthly_loss_rub: number;
  top_factors: TopFactor[];
  explanation: string | null;
  events_count: number;
  truth_is_anomaly: boolean;
}

export interface Substation {
  tp_id: string;
  city: string;
  lat: number;
  lon: number;
  voltage_kv: number;
  nominal_power_kva: number;
  has_input_meter: boolean;
  consumers_count: number;
  high_risk_count: number;
  avg_imbalance_pct: number | null;
  reactive_violators_count: number;
  voltage_below_gost_count: number;
}

export interface ReactiveRow {
  id: string;
  tp_id: string;
  name: string;
  address: string;
  segment: Segment;
  voltage_kv: number;
  tan_phi_limit: number;
  tan_phi_fact: number;
  tan_phi_p95: number;
  is_violator: boolean;
  voltage_below_gost_hours: number;
  ukrm_kvar: number;
  ukrm_capex_rub: number;
  freed_kva: number;
  savings_rub_year: number;
  payback_months: number;
}

export interface ForecastPoint {
  tp_id: string;
  timestamp: string;
  q_actual_kvar: number;
  q_forecast_kvar: number;
  p_actual_kw: number;
  tan_phi_forecast: number;
  ukrm_step_recommended_kvar: number;
}

export interface HistoricalAct {
  act_id: string;
  consumer_id: string;
  tp_id: string;
  act_date: string;
  violation_type: string;
  recovered_kwh: number;
  recovered_rub: number;
}

export interface Metrics {
  roc_auc: number;
  pr_auc: number;
  precision_at_50: number;
  recall_at_50: number;
  recall_at_70: number;
  false_alarm_rate_at_50: number;
  lift_at_50: number;
  recall_by_type: Record<string, number>;
  reactive_violators_detected: number;
  reactive_forecast_mae_kvar: number;
  reactive_forecast_mape_pct: number;
}

export interface Kpis {
  total_consumers: number;
  total_substations: number;
  high_risk_count: number;
  medium_risk_count: number;
  estimated_monthly_loss_rub: number;
  ml_precision_at_50: number;
  ml_recall_at_70: number;
  ml_lift_at_50: number;
  ml_roc_auc: number;
  reactive_violators_count: number;
  ukrm_total_kvar: number;
  ukrm_total_capex_rub: number;
  ukrm_total_savings_rub_year: number;
  ukrm_avg_payback_months: number;
}

export interface Summary {
  meta: { generated_at: string; period_start: string; period_end: string; active_start: string };
  company_sales: string;
  company_grid: string;
  kpis: Kpis;
  substations: Substation[];
  consumers: Consumer[];
  reactive: ReactiveRow[];
  reactive_forecast: ForecastPoint[];
  historical_acts: HistoricalAct[];
  metrics: Metrics;
}

export interface ProfileEvent {
  ts: string;
  type: string;
}

export interface ConsumerProfile {
  p: number[];
  q: number[] | null;
  u: number[];
  events: ProfileEvent[];
}

export interface TpProfileFile {
  tp_id: string;
  timestamps: string[];
  weather_temp: number[];
  consumers: Record<string, ConsumerProfile>;
}

export interface TpInputFile {
  tp_id: string;
  timestamps: string[];
  p_input: number[];
  p_sum_consumers: number[];
  q_input: number[];
  imbalance_pct: number[];
}
