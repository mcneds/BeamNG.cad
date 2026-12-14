using System.Runtime.Serialization;
using System.Threading.Tasks;

namespace BeamNG.Cad.ConstructionFixture
{
    internal sealed class OrdinaryHelper { }

    [DataContract]
    public sealed class SavedSettings
    {
        [DataMember] public double Offset;
    }

    public sealed class OwnedEdit
    {
        private OwnedEdit() { }
        public static OwnedEdit Begin() { return new OwnedEdit(); }
#if EXTRA
        public static OwnedEdit Unchecked() { return new OwnedEdit(); }
#elif OVERLOAD
        public static OwnedEdit Begin(bool skipReview) { return new OwnedEdit(); }
#elif INTERNAL
        internal static OwnedEdit Unchecked() { return new OwnedEdit(); }
#elif RAW
        internal static void OpenAssembly(string path) { }
#elif WRITE
        public void SaveUnchecked() { }
#elif SETTER
        public int Offset { get; internal set; }
#elif FIELD
        public int Offset;
#elif CONSTRUCTOR
        internal OwnedEdit(string path) { }
#endif
        public void Commit() { }
    }

#if UNSAFE
    public sealed class OpenEdit
    {
        internal OpenEdit() { }
        public int Value { get; internal set; }
        public void Commit() { }
    }

    public static class NativeApi
    {
        public static Task<OpenEdit> BeginAsync() { return Task.FromResult(new OpenEdit()); }
    }
#endif
}
