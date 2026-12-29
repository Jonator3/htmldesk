use super::number_attr;
use crate::node::ElementData;

/// How good the value of a `<meter>` is, judged by where `optimum` lies.
#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub enum MeterZone {
    Optimum,
    SubOptimum,
    SubSubOptimum,
}

struct Meter {
    min: f64,
    max: f64,
    low: f64,
    high: f64,
    optimum: f64,
    value: f64,
}

impl Meter {
    fn of(element: &ElementData) -> Self {
        let get = |name| number_attr(element, name);
        let min = get("min").unwrap_or(0.0);
        let max = get("max").unwrap_or(1.0).max(min);
        let low = get("low").unwrap_or(min).clamp(min, max);
        let high = get("high").unwrap_or(max).clamp(low, max);
        Meter {
            min,
            max,
            low,
            high,
            optimum: get("optimum").unwrap_or((min + max) / 2.0).clamp(min, max),
            value: get("value").unwrap_or(0.0).clamp(min, max),
        }
    }

    fn part(&self, value: f64) -> u8 {
        if value < self.low {
            0
        } else if value > self.high {
            2
        } else {
            1
        }
    }
}

pub fn meter_fraction(element: &ElementData) -> f64 {
    let meter = Meter::of(element);
    match meter.max > meter.min {
        true => (meter.value - meter.min) / (meter.max - meter.min),
        false => 0.0,
    }
}

pub fn meter_zone(element: &ElementData) -> MeterZone {
    let meter = Meter::of(element);
    match meter.part(meter.value).abs_diff(meter.part(meter.optimum)) {
        0 => MeterZone::Optimum,
        1 => MeterZone::SubOptimum,
        _ => MeterZone::SubSubOptimum,
    }
}

/// `None` for a bar without `value`: the amount of work is not known.
pub fn progress_fraction(element: &ElementData) -> Option<f64> {
    let value = number_attr(element, "value")?;
    let max = number_attr(element, "max").filter(|m| *m > 0.0).unwrap_or(1.0);
    Some((value / max).clamp(0.0, 1.0))
}
