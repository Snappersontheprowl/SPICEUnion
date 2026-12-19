#include "su/result_reader.hpp"

#include <gtest/gtest.h>

#include <chrono>
#include <cmath>
#include <filesystem>
#include <string>

namespace {

class TemporaryDirectory {
 public:
  TemporaryDirectory() {
    const auto now = std::chrono::steady_clock::now().time_since_epoch().count();
    path_ = std::filesystem::temp_directory_path() /
            ("spiceunion_result_reader_test_" + std::to_string(now));
    std::filesystem::create_directories(path_);
  }

  ~TemporaryDirectory() {
    std::error_code error;
    std::filesystem::remove_all(path_, error);
  }

  const std::filesystem::path& path() const {
    return path_;
  }

 private:
  std::filesystem::path path_;
};

}  // namespace

TEST(ResultDirectoryTest, FindsLexicographicallyFirstRawDirectory) {
  TemporaryDirectory temp;
  std::filesystem::create_directories(temp.path() / "z.raw");
  std::filesystem::create_directories(temp.path() / "a.raw");
  std::filesystem::create_directories(temp.path() / "not_raw");

  const auto result = su::find_result_directory(temp.path().string());

  ASSERT_TRUE(result.ok()) << result.error_message;
  EXPECT_TRUE(result.value.raw_directory_found);
  EXPECT_EQ(std::filesystem::path(result.value.path).filename(), "a.raw");
}

TEST(ResultDirectoryTest, FallsBackToWorkDirWhenRawDirectoryIsAbsent) {
  TemporaryDirectory temp;
  std::filesystem::create_directories(temp.path() / "spectre.out");

  const auto result = su::find_result_directory(temp.path().string());

  ASSERT_TRUE(result.ok()) << result.error_message;
  EXPECT_FALSE(result.value.raw_directory_found);
  EXPECT_EQ(std::filesystem::path(result.value.path), temp.path());
}

TEST(ResultDirectoryTest, ReportsMissingWorkDir) {
  TemporaryDirectory temp;
  const auto missing = temp.path() / "missing";

  const auto result = su::find_result_directory(missing.string());

  EXPECT_FALSE(result.ok());
  EXPECT_EQ(result.status, su::ResultStatus::kDirectoryNotFound);
}

TEST(ResultDirectoryTest, RejectsEmptyWorkDir) {
  const auto result = su::find_result_directory("");

  EXPECT_FALSE(result.ok());
  EXPECT_EQ(result.status, su::ResultStatus::kInvalidInput);
}

TEST(AcMathTest, DerivesMagnitudeDbAndPhaseDegFromComplexResponse) {
  su::AcResponse response;
  response.signal = "vout";
  response.frequency_hz = {1.0, 10.0};
  response.real = {1.0, 0.0};
  response.imag = {0.0, 1.0};

  const auto result = su::derive_ac_view(response);

  ASSERT_TRUE(result.ok()) << result.error_message;
  ASSERT_EQ(result.value.size(), 2U);
  EXPECT_DOUBLE_EQ(result.value.frequency_hz[0], 1.0);
  EXPECT_NEAR(result.value.magnitude_db[0], 0.0, 1.0e-12);
  EXPECT_NEAR(result.value.phase_deg[0], 0.0, 1.0e-12);
  EXPECT_NEAR(result.value.magnitude_db[1], 0.0, 1.0e-12);
  EXPECT_NEAR(result.value.phase_deg[1], 90.0, 1.0e-12);
}

TEST(AcMathTest, RejectsInconsistentAcResponseShape) {
  su::AcResponse response;
  response.frequency_hz = {1.0, 10.0};
  response.real = {1.0};
  response.imag = {0.0, 0.0};

  const auto result = su::derive_ac_view(response);

  EXPECT_FALSE(result.ok());
  EXPECT_EQ(result.status, su::ResultStatus::kInvalidInput);
}

TEST(AcMathTest, RejectsZeroMagnitudeWhenDerivingDbView) {
  su::AcResponse response;
  response.frequency_hz = {1.0};
  response.real = {0.0};
  response.imag = {0.0};

  const auto result = su::derive_ac_view(response);

  EXPECT_FALSE(result.ok());
  EXPECT_EQ(result.status, su::ResultStatus::kInvalidInput);
}

TEST(AcMathTest, CalculatesUgbwAndPhaseMarginWithInterpolation) {
  su::AcDerivedView view;
  view.frequency_hz = {1.0e6, 2.0e6};
  view.magnitude_db = {6.0, -6.0};
  view.phase_deg = {-90.0, -150.0};

  const auto result = su::calculate_ugbw_and_phase_margin(view);

  ASSERT_TRUE(result.ok()) << result.error_message;
  EXPECT_NEAR(result.value.unity_gain_bandwidth_hz, 1.5e6, 1.0e-6);
  EXPECT_NEAR(result.value.phase_margin_deg, 60.0, 1.0e-12);
}

TEST(AcMathTest, RejectsMissingAmbiguousAndUnorderedCrossings) {
  su::AcDerivedView view;
  view.frequency_hz = {1, 10, 100, 1000};
  view.phase_deg = {-10, -20, -30, -40};
  for (const auto& mag : std::vector<std::vector<double>>{
           {20, 10, 2, 1}, {-1, -2, -3, -4}, {2, -1, 1, -1},
           {1, 0, 0, -1}, {1, 0, 1, -1}, {1, 1, 1, 0}}) {
    view.magnitude_db = mag;
    EXPECT_FALSE(su::calculate_ugbw_and_phase_margin(view).ok());
  }
  view.frequency_hz = {1, 10, 10, 100};
  view.magnitude_db = {3, 2, 0, -1};
  EXPECT_FALSE(su::calculate_ugbw_and_phase_margin(view).ok());
}

TEST(AcMathTest, UnwrapsSignedMarginAndHandlesSpectreReturnRatio) {
  su::AcDerivedView view;
  view.frequency_hz = {1, 10, 100};
  view.magnitude_db = {1, 0, -1};
  view.phase_deg = {-150, 170, 140};
  const auto ac = su::calculate_ugbw_and_phase_margin(view);
  ASSERT_TRUE(ac.ok());
  EXPECT_DOUBLE_EQ(ac.value.unity_gain_bandwidth_hz, 10);
  EXPECT_DOUBLE_EQ(ac.value.phase_margin_deg, -10);
  view.phase_deg = {30, -10, -40};
  const auto stb = su::calculate_ugbw_and_phase_margin(view, true);
  ASSERT_TRUE(stb.ok());
  EXPECT_DOUBLE_EQ(stb.value.phase_margin_deg, -10);
}

TEST(AcMathTest, RejectsEmptyDerivedViewForUgbw) {
  const auto result = su::calculate_ugbw_and_phase_margin({});

  EXPECT_FALSE(result.ok());
  EXPECT_EQ(result.status, su::ResultStatus::kInvalidInput);
}

TEST(TranMathTest, CalculatesSettlingTimeAfterLastOutOfBandSample) {
  su::TranWaveform waveform;
  waveform.signal = "vout";
  waveform.time_s = {0.0, 1.0, 2.0, 3.0};
  waveform.value = {0.0, 0.95, 1.02, 1.0};

  const auto result = su::calculate_settling_time(waveform, 1.0, 0.03);

  ASSERT_TRUE(result.ok()) << result.error_message;
  EXPECT_DOUBLE_EQ(result.value.settling_time_s, 2.0);
}

TEST(TranMathTest, ReturnsZeroWhenWaveformAlwaysWithinBand) {
  su::TranWaveform waveform;
  waveform.time_s = {0.0, 1.0, 2.0};
  waveform.value = {0.99, 1.0, 1.01};

  const auto result = su::calculate_settling_time(waveform, 1.0, 0.02);

  ASSERT_TRUE(result.ok()) << result.error_message;
  EXPECT_DOUBLE_EQ(result.value.settling_time_s, 0.0);
}

TEST(TranMathTest, ReturnsLastTimeWhenWaveformNeverSettles) {
  su::TranWaveform waveform;
  waveform.time_s = {0.0, 1.0, 2.0};
  waveform.value = {0.0, 0.5, 0.8};

  const auto result = su::calculate_settling_time(waveform, 1.0, 0.01);

  ASSERT_TRUE(result.ok()) << result.error_message;
  EXPECT_DOUBLE_EQ(result.value.settling_time_s, 2.0);
}

TEST(TranMathTest, HandlesZeroTargetWithExactBand) {
  su::TranWaveform waveform;
  waveform.time_s = {0.0, 1.0, 2.0};
  waveform.value = {0.1, 0.0, 0.0};

  const auto result = su::calculate_settling_time(waveform, 0.0, 0.01);

  ASSERT_TRUE(result.ok()) << result.error_message;
  EXPECT_DOUBLE_EQ(result.value.settling_time_s, 1.0);
}

TEST(TranMathTest, RejectsInvalidWaveformShape) {
  su::TranWaveform waveform;
  waveform.time_s = {0.0, 1.0};
  waveform.value = {0.0};

  const auto result = su::calculate_settling_time(waveform, 1.0);

  EXPECT_FALSE(result.ok());
  EXPECT_EQ(result.status, su::ResultStatus::kInvalidInput);
}

TEST(ResultReaderBackendStatusTest, FileReadersReportCurrentBackendStatus) {
#if SPICEUNION_ENABLE_LIBPSF_READER
  EXPECT_EQ(su::read_dc_value("result.raw", "vout").status, su::ResultStatus::kFileNotFound);
  EXPECT_EQ(su::read_dc_sweep("result.raw", "Vin", "vout").status, su::ResultStatus::kFileNotFound);
  EXPECT_EQ(su::read_ac_response("result.raw", "vout").status, su::ResultStatus::kFileNotFound);
  EXPECT_EQ(su::read_tran_waveform("result.raw", "vout").status, su::ResultStatus::kFileNotFound);
#else
  EXPECT_EQ(su::read_dc_value("result.raw", "vout").status, su::ResultStatus::kUnsupportedFormat);
  EXPECT_EQ(su::read_dc_sweep("result.raw", "Vin", "vout").status,
            su::ResultStatus::kUnsupportedFormat);
  EXPECT_EQ(su::read_ac_response("result.raw", "vout").status,
            su::ResultStatus::kUnsupportedFormat);
  EXPECT_EQ(su::read_tran_waveform("result.raw", "vout").status,
            su::ResultStatus::kUnsupportedFormat);
#endif
  EXPECT_EQ(su::read_sensitivity_legacy("work").status, su::ResultStatus::kUnsupportedFormat);
}

#if SPICEUNION_ENABLE_LIBPSF_READER

TEST(LibpsfDcReaderTest, ReadsMinimalProjectFixtureDcOpScalar) {
  const std::filesystem::path fixture =
      std::filesystem::path(SPICEUNION_FIXTURE_ROOT) / "psf" / "dc_op_minimal.raw";

  ASSERT_TRUE(std::filesystem::is_regular_file(fixture / "dcOp.dc")) << fixture;

  const auto result = su::read_dc_value(fixture.string(), "vout");

  ASSERT_TRUE(result.ok()) << result.error_message;
  EXPECT_EQ(result.value.signal, "vout");
  EXPECT_DOUBLE_EQ(result.value.value, 2.5);
}

TEST(LibpsfDcReaderTest, ReportsMissingSignal) {
  const std::filesystem::path fixture =
      std::filesystem::path(SPICEUNION_FIXTURE_ROOT) / "psf" / "dc_op_minimal.raw";

  ASSERT_TRUE(std::filesystem::is_regular_file(fixture / "dcOp.dc")) << fixture;

  const auto result = su::read_dc_value(fixture.string(), "missing_signal");

  EXPECT_FALSE(result.ok());
  EXPECT_EQ(result.status, su::ResultStatus::kSignalNotFound);
}

TEST(LibpsfDcReaderTest, ReadsSpectreClProjectFixtureDcOpScalar) {
  const std::filesystem::path fixture =
      std::filesystem::path(SPICEUNION_FIXTURE_ROOT) / "psf" / "spectre_materials_dc_op.raw";

  ASSERT_TRUE(std::filesystem::is_regular_file(fixture / "dcOp.dc")) << fixture;

  const auto result = su::read_dc_value(fixture.string(), "net6");

  ASSERT_TRUE(result.ok()) << result.error_message;
  EXPECT_EQ(result.value.signal, "net6");
  EXPECT_DOUBLE_EQ(result.value.value, 0.8);
}

TEST(LibpsfDcSweepReaderTest, ReadsSpectreResistorDividerDcFixture) {
  const std::filesystem::path fixture =
      std::filesystem::path(SPICEUNION_FIXTURE_ROOT) / "psf" / "spectre_resistor_divider_dc.raw";

  ASSERT_TRUE(std::filesystem::is_regular_file(fixture / "dc.dc")) << fixture;

  const auto result = su::read_dc_sweep(fixture.string(), "vin_dc", "out");

  ASSERT_TRUE(result.ok()) << result.error_message;
  EXPECT_EQ(result.value.sweep_name, "vin_dc");
  EXPECT_EQ(result.value.signal, "out");
  ASSERT_EQ(result.value.size(), 11U);
  EXPECT_TRUE(result.value.shape_consistent());
  EXPECT_DOUBLE_EQ(result.value.sweep_values[0], 0.0);
  EXPECT_NEAR(result.value.sweep_values[1], 0.1, 1.0e-15);
  EXPECT_NEAR(result.value.values[1], 0.025, 1.0e-15);
}

TEST(LibpsfDcSweepReaderTest, ReportsMissingSweep) {
  const std::filesystem::path fixture =
      std::filesystem::path(SPICEUNION_FIXTURE_ROOT) / "psf" / "spectre_resistor_divider_dc.raw";

  ASSERT_TRUE(std::filesystem::is_regular_file(fixture / "dc.dc")) << fixture;

  const auto result = su::read_dc_sweep(fixture.string(), "missing_sweep", "out");

  EXPECT_FALSE(result.ok());
  EXPECT_EQ(result.status, su::ResultStatus::kSignalNotFound);
}

TEST(LibpsfDcSweepReaderTest, ReportsMissingSignal) {
  const std::filesystem::path fixture =
      std::filesystem::path(SPICEUNION_FIXTURE_ROOT) / "psf" / "spectre_resistor_divider_dc.raw";

  ASSERT_TRUE(std::filesystem::is_regular_file(fixture / "dc.dc")) << fixture;

  const auto result = su::read_dc_sweep(fixture.string(), "vin_dc", "missing_signal");

  EXPECT_FALSE(result.ok());
  EXPECT_EQ(result.status, su::ResultStatus::kSignalNotFound);
}

TEST(LibpsfTranReaderTest, ReadsProjectFixtureTranWaveform) {
  const std::filesystem::path fixture =
      std::filesystem::path(SPICEUNION_FIXTURE_ROOT) / "psf" / "tran_time_sweep.raw";

  ASSERT_TRUE(std::filesystem::is_regular_file(fixture / "tran.tran")) << fixture;

  const auto result = su::read_tran_waveform(fixture.string(), "INN");

  ASSERT_TRUE(result.ok()) << result.error_message;
  EXPECT_EQ(result.value.signal, "INN");
  ASSERT_EQ(result.value.size(), 323U);
  EXPECT_DOUBLE_EQ(result.value.time_s[0], 0.0);
  EXPECT_NEAR(result.value.time_s[1], 2.0e-11, 1.0e-18);
  EXPECT_NEAR(result.value.time_s[4], 1.2e-10, 1.0e-18);
  EXPECT_NEAR(result.value.value[0], 0.6, 1.0e-12);
  EXPECT_NEAR(result.value.value[1], 0.575131, 1.0e-6);
  EXPECT_NEAR(result.value.value[4], 0.500197, 1.0e-6);
}

TEST(LibpsfTranReaderTest, ReportsMissingTranSignal) {
  const std::filesystem::path fixture =
      std::filesystem::path(SPICEUNION_FIXTURE_ROOT) / "psf" / "tran_time_sweep.raw";

  ASSERT_TRUE(std::filesystem::is_regular_file(fixture / "tran.tran")) << fixture;

  const auto result = su::read_tran_waveform(fixture.string(), "missing_signal");

  EXPECT_FALSE(result.ok());
  EXPECT_EQ(result.status, su::ResultStatus::kSignalNotFound);
}

TEST(LibpsfTranReaderTest, ReportsPsfxlTransientAsUnsupported) {
  const std::filesystem::path fixture =
      std::filesystem::path(SPICEUNION_FIXTURE_ROOT) / "psf" / "spectre_materials_psfxl_tran.raw";

  ASSERT_TRUE(std::filesystem::is_regular_file(fixture / "tran.tran.tran")) << fixture;
  ASSERT_TRUE(std::filesystem::is_regular_file(fixture / "tran.tran.tran.psfxl")) << fixture;
  ASSERT_TRUE(std::filesystem::is_regular_file(fixture / "tran.tran.tran.sig")) << fixture;

  const auto result = su::read_tran_waveform(fixture.string(), "net6", "tran.tran.tran");

  EXPECT_FALSE(result.ok());
  EXPECT_EQ(result.status, su::ResultStatus::kUnsupportedFormat);
}

TEST(LibpsfAcReaderTest, ReadsStbProjectFixtureAsComplexResponse) {
  const std::filesystem::path fixture = std::filesystem::path(SPICEUNION_FIXTURE_ROOT) / "psf" /
                                        "spectre_materials_stb_loop_gain.raw";

  ASSERT_TRUE(std::filesystem::is_regular_file(fixture / "stb.stb")) << fixture;

  const auto result = su::read_ac_response(fixture.string(), "loopGain", "stb.stb");

  ASSERT_TRUE(result.ok()) << result.error_message;
  EXPECT_EQ(result.value.signal, "loopGain");
  ASSERT_EQ(result.value.size(), 201U);
  EXPECT_TRUE(result.value.shape_consistent());
  EXPECT_DOUBLE_EQ(result.value.frequency_hz[0], 1.0);
  EXPECT_NEAR(result.value.frequency_hz[1], 1.12202, 1.0e-5);
  EXPECT_NEAR(result.value.frequency_hz[4], 1.58489, 1.0e-5);
  EXPECT_NEAR(result.value.real[0], -287890.0, 1.0);
  EXPECT_NEAR(result.value.imag[0], 26932.1, 1.0e-1);
  EXPECT_NEAR(result.value.real[1], -287245.0, 1.0);
  EXPECT_NEAR(result.value.imag[1], 30150.6, 1.0e-1);
}

TEST(LibpsfAcReaderTest, ReadsStandardAcProjectFixtureWithDefaultFilename) {
  const std::filesystem::path fixture =
      std::filesystem::path(SPICEUNION_FIXTURE_ROOT) / "psf" / "amp_ac_response.raw";

  ASSERT_TRUE(std::filesystem::is_regular_file(fixture / "ac.ac")) << fixture;

  const auto result = su::read_ac_response(fixture.string(), "net1");

  ASSERT_TRUE(result.ok()) << result.error_message;
  EXPECT_EQ(result.value.signal, "net1");
  ASSERT_EQ(result.value.size(), 51U);
  EXPECT_TRUE(result.value.shape_consistent());
  EXPECT_DOUBLE_EQ(result.value.frequency_hz[0], 1.0);
  EXPECT_NEAR(result.value.frequency_hz[1], 1.51356, 1.0e-5);
  EXPECT_NEAR(result.value.frequency_hz[4], 5.24807, 1.0e-5);
  EXPECT_NEAR(result.value.real[0], 1.00000109476, 1.0e-11);
  EXPECT_NEAR(result.value.imag[0], -3.33776e-7, 1.0e-12);
  EXPECT_NEAR(result.value.real[1], 1.00000109476, 1.0e-11);
  EXPECT_NEAR(result.value.imag[1], -5.05190e-7, 1.0e-12);
}

TEST(LibpsfAcReaderTest, ReportsMissingComplexResponseSignal) {
  const std::filesystem::path fixture = std::filesystem::path(SPICEUNION_FIXTURE_ROOT) / "psf" /
                                        "spectre_materials_stb_loop_gain.raw";

  ASSERT_TRUE(std::filesystem::is_regular_file(fixture / "stb.stb")) << fixture;

  const auto result = su::read_ac_response(fixture.string(), "missing_signal", "stb.stb");

  EXPECT_FALSE(result.ok());
  EXPECT_EQ(result.status, su::ResultStatus::kSignalNotFound);
}

TEST(LibpsfAcReaderTest, ReportsRealWaveformAsUnsupportedComplexResponse) {
  const std::filesystem::path fixture =
      std::filesystem::path(SPICEUNION_FIXTURE_ROOT) / "psf" / "tran_time_sweep.raw";

  ASSERT_TRUE(std::filesystem::is_regular_file(fixture / "tran.tran")) << fixture;

  const auto result = su::read_ac_response(fixture.string(), "INN", "tran.tran");

  EXPECT_FALSE(result.ok());
  EXPECT_EQ(result.status, su::ResultStatus::kUnsupportedFormat);
}

#endif
