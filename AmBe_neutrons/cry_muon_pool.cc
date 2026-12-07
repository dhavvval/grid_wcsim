// Pool of CRY v1.7 cosmic muons for the AmBe-tagger muon sample.
//
//   cry_muon_pool <cry data dir> <N muons> <seed> <out.txt>
//
// Writes one muon per line: "KE[MeV] u v w charge" (CRY frame, w vertical,
// w < 0 = downward) and <out.txt>.json with the CRY settings and the flux
// normalisation: muons per m^2 per s through a horizontal plane =
// N / (subboxLength^2 * timeSimulated), as in CRY's test/testLong.cc.
// send.py --tagger-sample muon aims these muons at the tagger.
//
// Build (wcsim container, after sourcing WCSim/sourceme):
//   g++ -std=c++11 -O2 cry_muon_pool.cc -I<cry>/src <cry>/lib/libCRY.a -o cry_muon_pool

#include "CRYGenerator.h"
#include "CRYSetup.h"
#include "CRYParticle.h"

#include <cstdio>
#include <cstdlib>
#include <random>
#include <sstream>
#include <string>
#include <vector>

namespace {
std::mt19937_64 gEngine;
std::uniform_real_distribution<double> gFlat(0.0, 1.0);
double FlatRandom() { return gFlat(gEngine); }

const double kLatitude = 41.84;   // Fermilab
const double kAltitude = 0.0;     // CRY tables: 0, 2100, 11300 m; Fermilab is ~225 m
const double kSubboxLength = 10.0;  // m
const char* kDate = "1-1-2025";
}

int main(int argc, char** argv)
{
  if (argc != 5) {
    std::fprintf(stderr, "usage: %s <cry data dir> <N muons> <seed> <out.txt>\n", argv[0]);
    return 1;
  }
  const std::string dataDir = argv[1];
  const long nWanted = std::atol(argv[2]);
  const unsigned long seed = std::strtoul(argv[3], 0, 10);
  const std::string outName = argv[4];

  std::ostringstream cfg;
  cfg << "returnNeutrons 0 returnProtons 0 returnGammas 0 returnElectrons 0 "
      << "returnMuons 1 returnPions 0 returnKaons 0 "
      << "date " << kDate << " latitude " << kLatitude << " altitude " << kAltitude
      << " subboxLength " << kSubboxLength;

  gEngine.seed(seed);
  CRYSetup* setup = new CRYSetup(cfg.str(), dataDir);
  setup->setRandomFunction(FlatRandom);
  CRYGenerator gen(setup);

  FILE* out = std::fopen(outName.c_str(), "w");
  if (!out) {
    std::fprintf(stderr, "cannot open %s\n", outName.c_str());
    return 1;
  }
  std::vector<CRYParticle*> ev;
  long nMuons = 0, nShowers = 0, nMulti = 0;
  while (nMuons < nWanted) {
    ev.clear();
    gen.genEvent(&ev);
    ++nShowers;
    int inShower = 0;
    for (size_t j = 0; j < ev.size(); ++j) {
      CRYParticle* p = ev[j];
      if (p->id() == CRYParticle::Muon) {
        std::fprintf(out, "%.6f %.8f %.8f %.8f %d\n", p->ke(), p->u(), p->v(), p->w(), p->charge());
        ++nMuons;
        ++inShower;
      }
      delete p;
    }
    if (inShower > 1) ++nMulti;
  }
  std::fclose(out);

  const double t = gen.timeSimulated();
  const double box = gen.boxSizeUsed();
  FILE* js = std::fopen((outName + ".json").c_str(), "w");
  std::fprintf(js,
      "{\n  \"generator\": \"CRY v1.7 (larsoft v1_7f Linux64bit+3.10-2.17-e10-prof)\",\n"
      "  \"setup\": \"%s\",\n  \"seed\": %lu,\n  \"n_muons\": %ld,\n  \"n_showers\": %ld,\n"
      "  \"n_showers_multi_muon\": %ld,\n  \"time_simulated_s\": %.9g,\n  \"box_size_m\": %.9g,\n"
      "  \"muon_flux_horizontal_per_m2_s\": %.9g,\n"
      "  \"columns\": \"KE_MeV u v w charge (CRY frame, w vertical, w<0 downward)\"\n}\n",
      cfg.str().c_str(), seed, nMuons, nShowers, nMulti, t, box, nMuons / (box * box * t));
  std::fclose(js);
  std::printf("%ld muons from %ld showers in %.3f s simulated, flux %.4g /m2/s\n",
              nMuons, nShowers, t, nMuons / (box * box * t));
  return 0;
}
