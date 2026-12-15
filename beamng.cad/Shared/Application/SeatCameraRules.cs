using System;
using System.Collections.Generic;
using System.Linq;

namespace BeamNG.Cad.Engineering
{
    public static class SeatCameraRules
    {
        public const int MaximumHeightM = 3;

        // Off is a host action. An enabled camera requires exactly one resolved owner.
        public static void RequireOwner(IEnumerable<string> componentIds, string owner)
        {
            if (string.IsNullOrWhiteSpace(owner) ||
                componentIds.Count(id => string.Equals(id, owner, StringComparison.Ordinal)) != 1)
                throw new InvalidOperationException(
                    "missing_component: the saved seat component is missing or ambiguous. Review project assignments.");
        }

        public static void ValidateHeight(double heightM)
        {
            if (double.IsNaN(heightM) || heightM < 0 || heightM > MaximumHeightM)
                throw new ArgumentOutOfRangeException("heightM",
                    "Seat height must be between 0 and " + MaximumHeightM + " metres.");
        }
    }
}
