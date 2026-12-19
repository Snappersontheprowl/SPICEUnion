#include "su/result_reader.hpp"

#include "src/parse/psf_ascii_backend.hpp"

#ifdef SPICEUNION_ENABLE_LIBPSF_READER
#include "src/parse/libpsf_backend.hpp"
#endif

#include <algorithm>
#include <cmath>
#include <filesystem>
#include <functional>
#include <limits>
#include <string>
#include <vector>

namespace su {
namespace {

constexpr double kPi = 3.141592653589793238462643383279502884;

bool finite(double value) {
  return std::isfinite(value);
}

bool all_finite(const std::vector<double>& values) {
  return std::all_of(values.begin(), values.end(), [](double value) { return finite(value); });
}

constexpr const char* kDcOpFilename = "dcOp.dc";

}  // namespace

ReadResult<ResultDirectory> find_result_directory(const std::string& work_dir) {
  if (work_dir.empty()) {
    return ReadResult<ResultDirectory>::failure(ResultStatus::kInvalidInput,
                                                "work_dir must not be empty");
  }

  const std::filesystem::path work_path(work_dir);
  std::error_code error;
  if (!std::filesystem::exists(work_path, error) ||
      !std::filesystem::is_directory(work_path, error)) {
    return ReadResult<ResultDirectory>::failure(
        ResultStatus::kDirectoryNotFound,
        "work_dir does not exist or is not a directory: " + work_dir);
  }

  std::vector<std::filesystem::path> raw_directories;
  for (std::filesystem::directory_iterator it(work_path, error), end; !error && it != end;
       it.increment(error)) {
    const auto& entry = *it;
    if (entry.is_directory(error) && entry.path().extension() == ".raw") {
      raw_directories.push_back(entry.path());
    }
  }

  if (error) {
    return ReadResult<ResultDirectory>::failure(
        ResultStatus::kParseError, "failed to scan result directory: " + error.message());
  }

  if (raw_directories.empty()) {
    return ReadResult<ResultDirectory>::success({work_path.string(), false});
  }

  std::sort(raw_directories.begin(), raw_directories.end());
  return ReadResult<ResultDirectory>::success({raw_directories.front().string(), true});
}

ReadResult<ScalarResult> read_dc_value(const std::string& result_dir,
                                       const std::string& signal_name,
                                       ResultFormat format) {
  if (result_dir.empty()) {
    return ReadResult<ScalarResult>::failure(ResultStatus::kInvalidInput,
                                             "result_dir must not be empty");
  }
  if (signal_name.empty()) {
    return ReadResult<ScalarResult>::failure(ResultStatus::kInvalidInput,
                                             "signal_name must not be empty");
  }

  if (format == ResultFormat::kPsfAscii) {
    return parse::read_dc_value_with_ascii(result_dir, signal_name);
  }
  if (format == ResultFormat::kPsfxl) {
    return ReadResult<ScalarResult>::failure(
        ResultStatus::kUnsupportedFormat,
        "PSFXL transient reading is not supported: " + signal_name);
  }
  if (format == ResultFormat::kBinPsf) {
#ifdef SPICEUNION_ENABLE_LIBPSF_READER
    return parse::read_dc_value_with_libpsf(result_dir, signal_name);
#else
    return ReadResult<ScalarResult>::failure(
        ResultStatus::kUnsupportedFormat,
        "dcOp.dc BINPSF reading requires SPICEUNION_ENABLE_LIBPSF_READER");
#endif
  }

  const auto psf_file = std::filesystem::path(result_dir) / kDcOpFilename;
  if (std::filesystem::is_regular_file(psf_file) &&
      parse::is_psf_ascii_file(psf_file.string())) {
    return parse::read_dc_value_with_ascii(result_dir, signal_name);
  }

#ifdef SPICEUNION_ENABLE_LIBPSF_READER
  return parse::read_dc_value_with_libpsf(result_dir, signal_name);
#else
  return ReadResult<ScalarResult>::failure(ResultStatus::kUnsupportedFormat,
                                           "dcOp.dc reading requires SPICEUNION_ENABLE_LIBPSF_READER");
#endif
}

ReadResult<DcSweep> read_dc_sweep(const std::string& result_dir,
                                  const std::string& sweep_name,
                                  const std::string& signal_name,
                                  const std::string& filename,
                                  ResultFormat format) {
  if (format == ResultFormat::kPsfAscii) {
    return parse::read_dc_sweep_with_ascii(result_dir, sweep_name, signal_name, filename);
  }
  if (format == ResultFormat::kPsfxl) {
    return ReadResult<DcSweep>::failure(
        ResultStatus::kUnsupportedFormat,
        "PSFXL transient reading is not supported: " + signal_name);
  }
  if (format == ResultFormat::kBinPsf) {
#ifdef SPICEUNION_ENABLE_LIBPSF_READER
    return parse::read_dc_sweep_with_libpsf(result_dir, sweep_name, signal_name, filename);
#else
    return ReadResult<DcSweep>::failure(
        ResultStatus::kUnsupportedFormat,
        "DC sweep BINPSF reading requires SPICEUNION_ENABLE_LIBPSF_READER");
#endif
  }

  const auto psf_file = std::filesystem::path(result_dir) / filename;
  if (std::filesystem::is_regular_file(psf_file) &&
      parse::is_psf_ascii_file(psf_file.string())) {
    return parse::read_dc_sweep_with_ascii(result_dir, sweep_name, signal_name, filename);
  }

#ifdef SPICEUNION_ENABLE_LIBPSF_READER
  return parse::read_dc_sweep_with_libpsf(result_dir, sweep_name, signal_name, filename);
#else
  return ReadResult<DcSweep>::failure(ResultStatus::kUnsupportedFormat,
                                      "DC sweep file reading requires SPICEUNION_ENABLE_LIBPSF_READER");
#endif
}

ReadResult<AcResponse> read_ac_response(const std::string& result_dir,
                                        const std::string& signal_name,
                                        const std::string& filename,
                                        ResultFormat format) {
  if (format == ResultFormat::kPsfAscii) {
    return parse::read_ac_response_with_ascii(result_dir, signal_name, filename);
  }
  if (format == ResultFormat::kPsfxl) {
    return ReadResult<AcResponse>::failure(
        ResultStatus::kUnsupportedFormat,
        "PSFXL transient reading is not supported: " + signal_name);
  }
  if (format == ResultFormat::kBinPsf) {
#ifdef SPICEUNION_ENABLE_LIBPSF_READER
    return parse::read_ac_response_with_libpsf(result_dir, signal_name, filename);
#else
    return ReadResult<AcResponse>::failure(
        ResultStatus::kUnsupportedFormat,
        "AC/STB BINPSF reading requires SPICEUNION_ENABLE_LIBPSF_READER");
#endif
  }

  const auto psf_file = std::filesystem::path(result_dir) / filename;
  if (std::filesystem::is_regular_file(psf_file) &&
      parse::is_psf_ascii_file(psf_file.string())) {
    return parse::read_ac_response_with_ascii(result_dir, signal_name, filename);
  }

#ifdef SPICEUNION_ENABLE_LIBPSF_READER
  return parse::read_ac_response_with_libpsf(result_dir, signal_name, filename);
#else
  return ReadResult<AcResponse>::failure(ResultStatus::kUnsupportedFormat,
                                         "AC file reading requires SPICEUNION_ENABLE_LIBPSF_READER");
#endif
}

ReadResult<TranWaveform> read_tran_waveform(const std::string& result_dir,
                                            const std::string& signal_name,
                                            const std::string& filename,
                                            ResultFormat format) {
  if (format == ResultFormat::kPsfAscii) {
    return parse::read_tran_waveform_with_ascii(result_dir, signal_name, filename);
  }
  if (format == ResultFormat::kPsfxl) {
    return ReadResult<TranWaveform>::failure(
        ResultStatus::kUnsupportedFormat,
        "PSFXL transient reading is not supported: " + signal_name);
  }
  if (format == ResultFormat::kBinPsf) {
#ifdef SPICEUNION_ENABLE_LIBPSF_READER
    return parse::read_tran_waveform_with_libpsf(result_dir, signal_name, filename);
#else
    return ReadResult<TranWaveform>::failure(
        ResultStatus::kUnsupportedFormat,
        "transient BINPSF reading requires SPICEUNION_ENABLE_LIBPSF_READER");
#endif
  }

  const auto psf_file = std::filesystem::path(result_dir) / filename;
  if (std::filesystem::is_regular_file(psf_file) &&
      parse::is_psf_ascii_file(psf_file.string())) {
    return parse::read_tran_waveform_with_ascii(result_dir, signal_name, filename);
  }

#ifdef SPICEUNION_ENABLE_LIBPSF_READER
  return parse::read_tran_waveform_with_libpsf(result_dir, signal_name, filename);
#else
  return ReadResult<TranWaveform>::failure(ResultStatus::kUnsupportedFormat,
                                           "tran file reading requires SPICEUNION_ENABLE_LIBPSF_READER");
#endif
}

ReadResult<std::vector<SensitivityEntry>> read_sensitivity_legacy(const std::string& work_dir) {
  (void)work_dir;
  return ReadResult<std::vector<SensitivityEntry>>::failure(
      ResultStatus::kUnsupportedFormat, "legacy sensitivity reading is scheduled for M2.3");
}

ReadResult<AcDerivedView> derive_ac_view(const AcResponse& response) {
  if (!response.shape_consistent()) {
    return ReadResult<AcDerivedView>::failure(ResultStatus::kInvalidInput,
                                              "AC response vectors must have the same length");
  }
  if (response.frequency_hz.empty()) {
    return ReadResult<AcDerivedView>::failure(ResultStatus::kInvalidInput,
                                              "AC response must not be empty");
  }
  if (!all_finite(response.frequency_hz) || !all_finite(response.real) ||
      !all_finite(response.imag)) {
    return ReadResult<AcDerivedView>::failure(ResultStatus::kInvalidInput,
                                              "AC response contains non-finite values");
  }

  AcDerivedView view;
  view.frequency_hz = response.frequency_hz;
  view.magnitude_db.reserve(response.size());
  view.phase_deg.reserve(response.size());

  for (std::size_t i = 0; i < response.size(); ++i) {
    const double real = response.real[i];
    const double imag = response.imag[i];
    const double magnitude = std::hypot(real, imag);
    if (magnitude <= 0.0) {
      return ReadResult<AcDerivedView>::failure(ResultStatus::kInvalidInput,
                                                "AC response contains zero magnitude");
    }

    view.magnitude_db.push_back(20.0 * std::log10(magnitude));
    view.phase_deg.push_back(std::atan2(imag, real) * 180.0 / kPi);
  }

  return ReadResult<AcDerivedView>::success(std::move(view));
}

ReadResult<UgbwPhaseMarginResult> calculate_ugbw_and_phase_margin(
    const AcDerivedView& response, bool spectre_loop_gain) {
  if (!response.shape_consistent()) {
    return ReadResult<UgbwPhaseMarginResult>::failure(
        ResultStatus::kInvalidInput, "AC derived view vectors must have the same length");
  }
  if (response.frequency_hz.empty()) {
    return ReadResult<UgbwPhaseMarginResult>::failure(ResultStatus::kInvalidInput,
                                                      "AC derived view must not be empty");
  }
  if (!all_finite(response.frequency_hz) || !all_finite(response.magnitude_db) ||
      !all_finite(response.phase_deg)) {
    return ReadResult<UgbwPhaseMarginResult>::failure(ResultStatus::kInvalidInput,
                                                      "AC derived view contains non-finite values");
  }

  const auto& freq = response.frequency_hz;
  const auto& mag = response.magnitude_db;
  const auto& phase = response.phase_deg;
  if (freq.front() <= 0.0 ||
      std::adjacent_find(freq.begin(), freq.end(), std::greater_equal<double>()) != freq.end()) {
    return ReadResult<UgbwPhaseMarginResult>::failure(
        ResultStatus::kInvalidInput, "frequency must be positive and strictly increasing");
  }

  // Require samples on both sides. A single interior zero belongs to its left interval.
  const auto crossing =
      std::find_if(mag.begin(), mag.end(), [](double db) { return db <= 0.0; });
  if (crossing == mag.end() || crossing == mag.begin() || mag.back() >= 0.0 ||
      std::any_of(crossing + 1, mag.end(), [](double db) { return db >= 0.0; })) {
    return ReadResult<UgbwPhaseMarginResult>::failure(
        ResultStatus::kInvalidInput, "missing or ambiguous descending unity-gain crossing");
  }

  const auto i = static_cast<std::size_t>(crossing - mag.begin());
  const double fraction = mag[i - 1] / (mag[i - 1] - mag[i]);
  const double ugbw = freq[i - 1] + fraction * (freq[i] - freq[i - 1]);
  double angle = phase.front() - (spectre_loop_gain ? 180.0 : 0.0);
  angle -= 360.0 * std::floor((angle + 180.0) / 360.0);
  for (std::size_t j = 1; j <= i; ++j) {
    double delta = std::fmod(phase[j] - phase[j - 1], 360.0);
    if (delta > 180.0) delta -= 360.0;
    if (delta < -180.0) delta += 360.0;
    angle += (j == i ? fraction : 1.0) * delta;
  }
  return ReadResult<UgbwPhaseMarginResult>::success({ugbw, 180.0 + angle});
}

ReadResult<SettlingTimeResult> calculate_settling_time(const TranWaveform& waveform,
                                                       double target_value, double error_band) {
  if (!waveform.shape_consistent()) {
    return ReadResult<SettlingTimeResult>::failure(ResultStatus::kInvalidInput,
                                                   "waveform vectors must have the same length");
  }
  if (waveform.time_s.empty()) {
    return ReadResult<SettlingTimeResult>::failure(ResultStatus::kInvalidInput,
                                                   "waveform must not be empty");
  }
  if (!finite(target_value) || !finite(error_band) || error_band < 0.0) {
    return ReadResult<SettlingTimeResult>::failure(
        ResultStatus::kInvalidInput, "target value must be finite and error_band must be >= 0");
  }
  if (!all_finite(waveform.time_s) || !all_finite(waveform.value)) {
    return ReadResult<SettlingTimeResult>::failure(ResultStatus::kInvalidInput,
                                                   "waveform contains non-finite values");
  }

  const double tolerance = std::abs(target_value) * error_band;
  const double lower = target_value - tolerance;
  const double upper = target_value + tolerance;

  std::size_t last_out_of_band = std::numeric_limits<std::size_t>::max();
  for (std::size_t i = 0; i < waveform.size(); ++i) {
    if (waveform.value[i] < lower || waveform.value[i] > upper) {
      last_out_of_band = i;
    }
  }

  if (last_out_of_band == std::numeric_limits<std::size_t>::max()) {
    return ReadResult<SettlingTimeResult>::success({0.0});
  }
  if (last_out_of_band >= waveform.size() - 1) {
    return ReadResult<SettlingTimeResult>::success({waveform.time_s.back()});
  }
  return ReadResult<SettlingTimeResult>::success({waveform.time_s[last_out_of_band + 1]});
}

}  // namespace su
