#pragma once

#include <TGraph.h>
#include <TH1.h>
#include <TTree.h>
#include <algorithm>
#include <array>
#include <cmath>
#include <iomanip>
#include <limits>
#include <ostream>
#include <stdexcept>

namespace sqc {
constexpr int pads = 225;
constexpr double noCrossing = 300.;
constexpr const char* summaryHeader = "Group,Mean,RMS,VbdMin,RMS/Mean,IRatio,LKGMin,LKGMax,Valid\n";

struct Range {
    double low = std::numeric_limits<double>::infinity();
    double high = 0;
    void add(double value) {
        low = std::min(low, value);
        high = std::max(high, value);
    }
};

struct Result {
    // Pad IDs are one-based in the input files and output tree.
    std::array<TGraph, pads + 1> curves;
    std::array<double, pads + 1> vbd{}, leakage{};
    std::array<double, 15> columnMean{};
    std::array<Range, 3> ranges{};
    double minimum = std::numeric_limits<double>::infinity(), bias = 0, mean = 0, rms = 0;
    int valid = 0;
};

inline Result analyze(const TString& pattern, double temperature) {
    if (!std::isfinite(temperature)) throw std::invalid_argument("Invalid SQC temperature");
    Result result;
    TH1D distribution("sqcVbdStats", "", 100, 0, noCrossing);
    distribution.SetDirectory(nullptr);
    double rawMinimum = std::numeric_limits<double>::infinity();
    for (int pad = 1; pad <= pads; ++pad) {
        TString path = pattern;
        path.ReplaceAll("%d", TString::Format("%d", pad));
        auto& curve = result.curves[pad];
        curve = TGraph(path, "%lg,%*lg,%lg");
        if (curve.GetN() < 2) throw std::runtime_error("Missing or empty SQC curve: " + std::string(path.Data()));
        curve.SetName(Form("Pad_%03d", pad));
        double* v = curve.GetX();
        double* i = curve.GetY();
        for (int k = 0; k < curve.GetN(); ++k) {
            v[k] = std::abs(v[k]);
            i[k] = std::abs(i[k]);
            if (!std::isfinite(v[k]) || !std::isfinite(i[k]))
                throw std::runtime_error("Non-finite SQC point: " + std::string(path.Data()));
        }
        // Preserve the historical strict crossing and overflow convention.
        double corrected = noCrossing;
        for (int k = 1; k < curve.GetN(); ++k) {
            if (i[k-1] * 1e6 < 0.5 && i[k] * 1e6 > 0.5) {
                const double raw = v[k-1] + (v[k] - v[k-1]) * (0.5e-6 - i[k-1]) / (i[k] - i[k-1]);
                rawMinimum = std::min(rawMinimum, raw);
                corrected = raw - (temperature - 20.) * 1.1;
                break;
            }
        }
        result.vbd[pad] = corrected;
        result.minimum = std::min(result.minimum, corrected);
        result.valid += corrected >= 165 && corrected <= 195;
        distribution.Fill(corrected);
    }
    if (!std::isfinite(rawMinimum) || !distribution.GetMean())
        throw std::runtime_error("No usable SQC Vbd crossing");
    result.mean = distribution.GetMean();
    result.rms = distribution.GetRMS();
    result.bias = 0.8 * rawMinimum;
    for (int pad = 1; pad <= pads; ++pad) {
        const auto& curve = result.curves[pad];
        const double* v = curve.GetX();
        const double* i = curve.GetY();
        int k = 1;
        while (k < curve.GetN() && !(v[k-1] <= result.bias && result.bias <= v[k] && v[k] > v[k-1])) ++k;
        if (k == curve.GetN()) throw std::runtime_error(Form("Leakage bias outside pad %d sweep", pad));
        const double current = i[k-1] + (i[k] - i[k-1]) * (result.bias - v[k-1]) / (v[k] - v[k-1]);
        result.leakage[pad] = current;
        const int col = (pad - 1) % 15, row = (pad - 1) / 15;
        result.columnMean[col] += current;
        for (int edge = 0; edge <= 2; ++edge)
            if (std::min({col, row, 14-col, 14-row}) >= edge) result.ranges[edge].add(current);
    }
    for (double& value : result.columnMean) value /= 15;
    return result;
}

inline void writeSummary(std::ostream& csv, const Result& result) {
    // The inner selections affect leakage extrema only, as in the original tables.
    const char* labels[] = {"Needle", "Needle(inner)", "Needle(inner2)"};
    for (int edge = 0; edge <= 2; ++edge) {
        const auto& range = result.ranges[edge];
        if (range.low <= 0) throw std::runtime_error("Undefined SQC leakage ratio");
        csv << labels[edge] << ',' << std::fixed << std::setprecision(2)
            << result.mean << ',' << result.rms << ',' << result.minimum << ','
            << result.rms / result.mean * 100 << "%," << range.high / range.low << ','
            << std::scientific << range.low << ',' << range.high << ',' << result.valid << '\n';
    }
}

inline void writeTree(const Result& result) {
    int pad;
    double vbd, leakage;
    TTree tree("SQC_results", "SQC per-pad Vbd and leakage current");
    tree.Branch("pad_position", &pad, "pad_position/I");
    tree.Branch("vbd_corrected_20C_V", &vbd, "vbd_corrected_20C_V/D");
    tree.Branch("leakage_current_A", &leakage, "leakage_current_A/D");
    for (pad = 1; pad <= pads; ++pad) {
        vbd = result.vbd[pad];
        leakage = result.leakage[pad];
        tree.Fill();
    }
    if (tree.Write() <= 0) throw std::runtime_error("Cannot write SQC_results");
}
} // namespace sqc
